"""Signal analysis and CSV helpers."""

from __future__ import annotations

import csv
import math
from pathlib import Path

from pid_tuner_project_cli.core.models import DataSample, PerformanceMetrics


CSV_HEADER = ["timestamp", "target", "actual", "error", "output"]


class DataQualityError(ValueError):
    """Raised when a trace is unsafe or meaningless to analyze."""


def parse_csv_data(
    filepath: str | Path,
    *,
    delimiter: str = ",",
    has_header: bool = True,
) -> list[DataSample]:
    path = Path(filepath)
    samples: list[DataSample] = []

    with path.open("r", encoding="utf-8") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        for index, row in enumerate(reader):
            if has_header and index == 0:
                continue
            if not row:
                continue
            if row[0].strip().startswith("#"):
                continue
            samples.append(DataSample.from_row(row))
    return samples


def write_csv_data(filepath: str | Path, samples: list[DataSample]) -> None:
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(CSV_HEADER)
        for sample in samples:
            writer.writerow(sample.to_row())


def analyze(
    samples: list[DataSample],
    *,
    settling_band_pct: float = 2.0,
    output_limits: tuple[float, float] | None = None,
    min_samples: int = 10,
) -> PerformanceMetrics:
    validate_trace(
        samples,
        min_samples=min_samples,
        output_limits=output_limits,
    )

    timestamps = [sample.timestamp for sample in samples]
    targets = [sample.target for sample in samples]
    actuals = [sample.actual for sample in samples]
    errors = [sample.error for sample in samples]
    outputs = [sample.output for sample in samples]
    rel_time = [value - timestamps[0] for value in timestamps]

    target_ref = targets[-1]
    if abs(target_ref) < 1e-12:
        target_ref = sum(targets) / len(targets) if targets else 1.0
    if abs(target_ref) < 1e-12:
        target_ref = 1.0

    overshoot_pct = _compute_overshoot(actuals, targets, target_ref)
    settling_time_s = _compute_settling_time(rel_time, actuals, targets, settling_band_pct)
    rise_time_s = _compute_rise_time(rel_time, actuals, targets)
    oscillation_count = _count_oscillations(errors)

    tail_count = max(1, len(errors) // 5)
    tail_errors = [abs(value) for value in errors[-tail_count:]]
    sse = sum(tail_errors) / len(tail_errors)
    steady_state_error_pct = (sse / abs(target_ref)) * 100.0

    abs_errors = [abs(value) for value in errors]
    peak_error = max(abs_errors)
    mean_abs_error = sum(abs_errors) / len(abs_errors)
    rms_error = math.sqrt(sum(value * value for value in errors) / len(errors))
    is_diverging = _detect_divergence(abs_errors)

    is_saturated = False
    if output_limits is not None:
        out_min, out_max = output_limits
        span = abs(out_max - out_min)
        tolerance = max(1e-3, span * 0.01)
        touched = sum(
            1
            for value in outputs
            if value <= out_min + tolerance or value >= out_max - tolerance
        )
        is_saturated = touched > len(outputs) * 0.1

    return PerformanceMetrics(
        overshoot_pct=overshoot_pct,
        settling_time_s=settling_time_s,
        steady_state_error_pct=steady_state_error_pct,
        rise_time_s=rise_time_s,
        oscillation_count=oscillation_count,
        peak_error=peak_error,
        mean_abs_error=mean_abs_error,
        rms_error=rms_error,
        is_diverging=is_diverging,
        is_saturated=is_saturated,
        data_points=len(samples),
    )


def validate_trace(
    samples: list[DataSample],
    *,
    min_samples: int = 10,
    max_gap_ratio: float = 5.0,
    error_tolerance: float = 1e-4,
    output_limits: tuple[float, float] | None = None,
) -> None:
    if len(samples) < min_samples:
        raise DataQualityError(
            f"insufficient samples: got {len(samples)}, need at least {min_samples}"
        )

    for sample in samples:
        values = (
            sample.timestamp,
            sample.target,
            sample.actual,
            sample.error,
            sample.output,
        )
        if not all(math.isfinite(value) for value in values):
            raise DataQualityError("trace contains NaN or infinite values")

    intervals = [
        samples[index].timestamp - samples[index - 1].timestamp
        for index in range(1, len(samples))
    ]
    if any(interval <= 0.0 for interval in intervals):
        raise DataQualityError("timestamps must be strictly increasing")
    ordered = sorted(intervals)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        median_interval = ordered[middle]
    else:
        median_interval = (ordered[middle - 1] + ordered[middle]) / 2.0
    if max(intervals) > median_interval * max_gap_ratio:
        raise DataQualityError("trace contains a sampling gap larger than the allowed ratio")

    for index, sample in enumerate(samples):
        expected = sample.target - sample.actual
        tolerance = max(error_tolerance, abs(expected) * error_tolerance)
        if abs(sample.error - expected) > tolerance:
            raise DataQualityError(
                f"sample {index} error field does not equal target - actual"
            )

    if output_limits is not None:
        out_min, out_max = output_limits
        if not math.isfinite(out_min) or not math.isfinite(out_max) or out_min >= out_max:
            raise DataQualityError("output limits must be finite and ordered")


def summarize_samples(samples: list[DataSample], *, max_rows: int = 20) -> str:
    if not samples:
        return "No samples available."

    rows = ["timestamp,target,actual,error,output"]
    if len(samples) <= max_rows:
        subset = samples
    else:
        head = max_rows // 2
        tail = max_rows - head
        subset = samples[:head] + samples[-tail:]
    for sample in subset:
        rows.append(",".join(sample.to_row()))
    if len(samples) > len(subset):
        rows.insert(len(subset) // 2 + 1, "...")
    return "\n".join(rows)


def metrics_lines(metrics: PerformanceMetrics) -> list[str]:
    return [
        f"Overshoot: {metrics.overshoot_pct:.2f}%",
        f"Settling time: {metrics.settling_time_s:.3f}s",
        f"Steady-state error: {metrics.steady_state_error_pct:.2f}%",
        f"Rise time: {metrics.rise_time_s:.3f}s",
        f"Oscillation count: {metrics.oscillation_count}",
        f"Peak error: {metrics.peak_error:.4f}",
        f"Mean abs error: {metrics.mean_abs_error:.4f}",
        f"RMS error: {metrics.rms_error:.4f}",
        f"Diverging: {'yes' if metrics.is_diverging else 'no'}",
        f"Saturated: {'yes' if metrics.is_saturated else 'no'}",
        f"Data points: {metrics.data_points}",
    ]


def _compute_overshoot(
    actuals: list[float],
    targets: list[float],
    target_ref: float,
) -> float:
    final_target = targets[-1]
    step_size = abs(final_target - targets[0])
    if step_size < 1e-12:
        step_size = abs(target_ref)
    if final_target >= targets[0]:
        peak = max(actuals)
        if peak > final_target:
            return ((peak - final_target) / step_size) * 100.0
    else:
        trough = min(actuals)
        if trough < final_target:
            return ((final_target - trough) / step_size) * 100.0
    return 0.0


def _compute_settling_time(
    time_values: list[float],
    actuals: list[float],
    targets: list[float],
    settling_band_pct: float,
) -> float:
    final_target = targets[-1]
    band = max(abs(final_target) * settling_band_pct / 100.0, 1e-6)
    for start_index in range(len(actuals)):
        if all(
            abs(actual - target) <= band
            for actual, target in zip(actuals[start_index:], targets[start_index:])
        ):
            return time_values[start_index]
    return time_values[-1]


def _compute_rise_time(
    time_values: list[float],
    actuals: list[float],
    targets: list[float],
) -> float:
    start_target = targets[0]
    final_target = targets[-1]
    step = final_target - start_target
    if abs(step) < 1e-12:
        return 0.0
    low = start_target + step * 0.1
    high = start_target + step * 0.9
    low_index: int | None = None
    high_index: int | None = None
    if step > 0:
        for index, value in enumerate(actuals):
            if low_index is None and value >= low:
                low_index = index
            if low_index is not None and value >= high:
                high_index = index
                break
    else:
        for index, value in enumerate(actuals):
            if low_index is None and value <= low:
                low_index = index
            if low_index is not None and value <= high:
                high_index = index
                break
    if low_index is None or high_index is None:
        return 0.0
    return max(0.0, time_values[high_index] - time_values[low_index])


def _count_oscillations(errors: list[float]) -> int:
    oscillations = 0
    last_sign = 0
    for value in errors:
        if abs(value) < 1e-9:
            continue
        sign = 1 if value > 0 else -1
        if last_sign and sign != last_sign:
            oscillations += 1
        last_sign = sign
    return oscillations


def _detect_divergence(abs_errors: list[float]) -> bool:
    if len(abs_errors) < 6:
        return False
    chunk = max(2, len(abs_errors) // 3)
    head = abs_errors[:chunk]
    tail = abs_errors[-chunk:]
    head_mean = sum(head) / len(head)
    tail_mean = sum(tail) / len(tail)
    if head_mean < 1e-9:
        return tail_mean > 0.1
    return tail_mean > head_mean * 1.3
