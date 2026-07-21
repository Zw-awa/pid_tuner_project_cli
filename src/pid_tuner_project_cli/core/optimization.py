"""Bayesian-style optimization helpers for PID parameter search."""

from __future__ import annotations

from dataclasses import dataclass
import math
import random

from pid_tuner_project_cli.core.models import (
    OptimizationSettings,
    OptimizationTrial,
    OptimizationWeights,
    PIDParams,
    ParamLimits,
    PerformanceMetrics,
    Profile,
    TargetMetrics,
)


@dataclass(frozen=True)
class CandidatePrediction:
    params: PIDParams
    predicted_score: float
    uncertainty: float
    acquisition_score: float
    phase_label: str


def score_metrics(
    metrics: PerformanceMetrics,
    targets: TargetMetrics,
    weights: OptimizationWeights,
) -> tuple[float, dict[str, float]]:
    overshoot = metrics.overshoot_pct / max(targets.max_overshoot_pct, 1e-6)
    settling = metrics.settling_time_s / max(targets.max_settling_time_s, 1e-6)
    steady_state_error = metrics.steady_state_error_pct / max(targets.max_sse_pct, 1e-6)
    rise_time = metrics.rise_time_s / max(targets.max_settling_time_s, 1e-6)
    oscillation = metrics.oscillation_count / 10.0
    mean_abs_error = metrics.mean_abs_error
    rms_error = metrics.rms_error

    breakdown = {
        "overshoot": overshoot * weights.overshoot,
        "settling_time": settling * weights.settling_time,
        "steady_state_error": steady_state_error * weights.steady_state_error,
        "rise_time": rise_time * weights.rise_time,
        "oscillation": oscillation * weights.oscillation,
        "mean_abs_error": mean_abs_error * weights.mean_abs_error,
        "rms_error": rms_error * weights.rms_error,
        "divergence_penalty": weights.divergence_penalty if metrics.is_diverging else 0.0,
        "saturation_penalty": weights.saturation_penalty if metrics.is_saturated else 0.0,
        "target_bonus": -weights.target_bonus if metrics.meets_targets(targets) else 0.0,
    }
    score = sum(breakdown.values())
    return score, breakdown


def normalize_params(params: PIDParams, limits: ParamLimits) -> tuple[float, float, float]:
    return (
        _normalize_axis(params.kp, limits.kp_min, limits.kp_max),
        _normalize_axis(params.ki, limits.ki_min, limits.ki_max),
        _normalize_axis(params.kd, limits.kd_min, limits.kd_max),
    )


def denormalize_params(vector: tuple[float, float, float], limits: ParamLimits) -> PIDParams:
    return PIDParams(
        kp=_denormalize_axis(vector[0], limits.kp_min, limits.kp_max),
        ki=_denormalize_axis(vector[1], limits.ki_min, limits.ki_max),
        kd=_denormalize_axis(vector[2], limits.kd_min, limits.kd_max),
    )


def random_params(rng: random.Random, limits: ParamLimits) -> PIDParams:
    return PIDParams(
        kp=rng.uniform(limits.kp_min, limits.kp_max),
        ki=rng.uniform(limits.ki_min, limits.ki_max),
        kd=rng.uniform(limits.kd_min, limits.kd_max),
    )


def select_candidate(
    *,
    profile: Profile,
    trials: list[OptimizationTrial],
    settings: OptimizationSettings,
    strategy: str,
    rng: random.Random,
) -> CandidatePrediction:
    if len(trials) < settings.random_seed_trials:
        params = _random_strategy_candidate(profile, strategy, len(trials), settings, rng)
        phase_label = _phase_label(strategy, len(trials), settings)
        return CandidatePrediction(
            params=params,
            predicted_score=math.nan,
            uncertainty=math.nan,
            acquisition_score=math.nan,
            phase_label=phase_label,
        )

    surrogate = GaussianProcessSurrogate(settings=settings, limits=profile.limits)
    surrogate.fit(trials)
    candidates = [
        _strategy_pool_candidate(profile, strategy, len(trials), settings, rng)
        for _ in range(settings.candidate_pool_size)
    ]

    best_candidate: CandidatePrediction | None = None
    phase_label = _phase_label(strategy, len(trials), settings)
    for params in candidates:
        mean, sigma = surrogate.predict(params)
        acquisition = mean - settings.exploration_beta * sigma
        prediction = CandidatePrediction(
            params=params,
            predicted_score=mean,
            uncertainty=sigma,
            acquisition_score=acquisition,
            phase_label=phase_label,
        )
        if _too_close_to_existing(params, trials, profile.limits):
            continue
        if best_candidate is None or prediction.acquisition_score < best_candidate.acquisition_score:
            best_candidate = prediction

    if best_candidate is not None:
        return best_candidate

    fallback = _random_strategy_candidate(profile, strategy, len(trials), settings, rng)
    return CandidatePrediction(
        params=fallback,
        predicted_score=math.nan,
        uncertainty=math.nan,
        acquisition_score=math.nan,
        phase_label=phase_label,
    )


class GaussianProcessSurrogate:
    def __init__(self, *, settings: OptimizationSettings, limits: ParamLimits) -> None:
        self.settings = settings
        self.limits = limits
        self._x: list[tuple[float, float, float]] = []
        self._alpha: list[float] = []
        self._chol: list[list[float]] = []

    def fit(self, trials: list[OptimizationTrial]) -> None:
        self._x = [normalize_params(trial.params, self.limits) for trial in trials]
        y = [trial.score for trial in trials]
        if not self._x:
            self._alpha = []
            self._chol = []
            return
        kernel = [
            [
                self._kernel(self._x[row], self._x[col])
                + (self.settings.gp_noise if row == col else 0.0)
                for col in range(len(self._x))
            ]
            for row in range(len(self._x))
        ]
        self._chol = _cholesky(kernel)
        tmp = _forward_substitution(self._chol, y)
        self._alpha = _backward_substitution(_transpose_lower(self._chol), tmp)

    def predict(self, params: PIDParams) -> tuple[float, float]:
        if not self._x:
            return 0.0, 1.0
        point = normalize_params(params, self.limits)
        k_star = [self._kernel(point, train) for train in self._x]
        mean = sum(weight * value for weight, value in zip(k_star, self._alpha))
        solved = _forward_substitution(self._chol, k_star)
        variance = max(1e-9, 1.0 - sum(value * value for value in solved))
        return mean, math.sqrt(variance)

    def predict_grid(
        self,
        *,
        axis_x: str,
        axis_y: str,
        fixed: PIDParams,
        steps: int = 24,
    ) -> dict[str, list[list[float]] | list[float]]:
        x_values = _axis_values(self.limits, axis_x, steps)
        y_values = _axis_values(self.limits, axis_y, steps)
        mean_grid: list[list[float]] = []
        sigma_grid: list[list[float]] = []
        for y_value in y_values:
            mean_row: list[float] = []
            sigma_row: list[float] = []
            for x_value in x_values:
                params = PIDParams(kp=fixed.kp, ki=fixed.ki, kd=fixed.kd)
                params = _replace_axis(params, axis_x, x_value)
                params = _replace_axis(params, axis_y, y_value)
                mean, sigma = self.predict(params)
                mean_row.append(mean)
                sigma_row.append(sigma)
            mean_grid.append(mean_row)
            sigma_grid.append(sigma_row)
        return {
            "x_values": x_values,
            "y_values": y_values,
            "mean": mean_grid,
            "sigma": sigma_grid,
        }

    def _kernel(
        self,
        left: tuple[float, float, float],
        right: tuple[float, float, float],
    ) -> float:
        distance_sq = sum((l_value - r_value) ** 2 for l_value, r_value in zip(left, right))
        scale = max(self.settings.gp_length_scale, 1e-6)
        return math.exp(-0.5 * distance_sq / (scale * scale))


def _random_strategy_candidate(
    profile: Profile,
    strategy: str,
    iteration_index: int,
    settings: OptimizationSettings,
    rng: random.Random,
) -> PIDParams:
    if strategy == "digit_hierarchical":
        return _strategy_pool_candidate(profile, strategy, iteration_index, settings, rng)
    return random_params(rng, profile.limits)


def _strategy_pool_candidate(
    profile: Profile,
    strategy: str,
    iteration_index: int,
    settings: OptimizationSettings,
    rng: random.Random,
) -> PIDParams:
    if strategy == "digit_hierarchical":
        return _digit_hierarchical_candidate(profile, iteration_index, settings, rng)
    return random_params(rng, profile.limits)


def _digit_hierarchical_candidate(
    profile: Profile,
    iteration_index: int,
    settings: OptimizationSettings,
    rng: random.Random,
) -> PIDParams:
    phase_index = min(2, max(0, iteration_index // max(settings.phase_window, 1)))
    center = profile.pid
    phase_span_factor = (1.0, 0.35, 0.12)[phase_index]
    steps = (
        _phase_step(profile.limits.kp_min, profile.limits.kp_max, phase_index),
        _phase_step(profile.limits.ki_min, profile.limits.ki_max, phase_index),
        _phase_step(profile.limits.kd_min, profile.limits.kd_max, phase_index),
    )
    spans = (
        (profile.limits.kp_max - profile.limits.kp_min) * phase_span_factor,
        (profile.limits.ki_max - profile.limits.ki_min) * phase_span_factor,
        (profile.limits.kd_max - profile.limits.kd_min) * phase_span_factor,
    )
    return profile.limits.clamp(
        PIDParams(
            kp=_snap_value(
                rng.uniform(center.kp - spans[0], center.kp + spans[0]),
                steps[0],
            ),
            ki=_snap_value(
                rng.uniform(center.ki - spans[1], center.ki + spans[1]),
                steps[1],
            ),
            kd=_snap_value(
                rng.uniform(center.kd - spans[2], center.kd + spans[2]),
                steps[2],
            ),
        )
    )


def update_profile_center(
    profile: Profile,
    params: PIDParams,
) -> Profile:
    return Profile(
        id=profile.id,
        name=profile.name,
        description=profile.description,
        pid=params,
        limits=profile.limits,
        targets=profile.targets,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
        output_limits=profile.output_limits,
    )


def phase_label_for_trial(
    *,
    strategy: str,
    iteration_index: int,
    settings: OptimizationSettings,
) -> str:
    return _phase_label(strategy, iteration_index, settings)


def _phase_label(strategy: str, iteration_index: int, settings: OptimizationSettings) -> str:
    if strategy != "digit_hierarchical":
        return "global_bo"
    phase_index = min(2, max(0, iteration_index // max(settings.phase_window, 1)))
    return (
        "digit_phase_1_coarse",
        "digit_phase_2_decimal",
        "digit_phase_3_refine",
    )[phase_index]


def _phase_step(min_value: float, max_value: float, phase_index: int) -> float:
    span = max(max_value - min_value, 1e-6)
    exponent = math.floor(math.log10(span))
    coarse = max(10 ** exponent / 2.0, span / 10.0)
    if phase_index == 0:
        return coarse
    if phase_index == 1:
        return max(coarse / 5.0, 0.1)
    return max(coarse / 50.0, 0.01)


def _snap_value(value: float, step: float) -> float:
    if step <= 0:
        return value
    return round(value / step) * step


def _normalize_axis(value: float, axis_min: float, axis_max: float) -> float:
    span = max(axis_max - axis_min, 1e-9)
    return (value - axis_min) / span


def _denormalize_axis(value: float, axis_min: float, axis_max: float) -> float:
    return axis_min + value * (axis_max - axis_min)


def _distance(
    left: PIDParams,
    right: PIDParams,
    limits: ParamLimits,
) -> float:
    left_n = normalize_params(left, limits)
    right_n = normalize_params(right, limits)
    return math.sqrt(sum((l_value - r_value) ** 2 for l_value, r_value in zip(left_n, right_n)))


def _too_close_to_existing(
    params: PIDParams,
    trials: list[OptimizationTrial],
    limits: ParamLimits,
) -> bool:
    return any(_distance(params, trial.params, limits) < 0.03 for trial in trials)


def _cholesky(matrix: list[list[float]]) -> list[list[float]]:
    size = len(matrix)
    lower = [[0.0 for _ in range(size)] for _ in range(size)]
    for row in range(size):
        for col in range(row + 1):
            total = sum(lower[row][k] * lower[col][k] for k in range(col))
            if row == col:
                lower[row][col] = math.sqrt(max(matrix[row][row] - total, 1e-12))
            else:
                lower[row][col] = (matrix[row][col] - total) / lower[col][col]
    return lower


def _forward_substitution(lower: list[list[float]], vector: list[float]) -> list[float]:
    result = [0.0 for _ in range(len(vector))]
    for row in range(len(vector)):
        total = sum(lower[row][col] * result[col] for col in range(row))
        result[row] = (vector[row] - total) / lower[row][row]
    return result


def _backward_substitution(upper: list[list[float]], vector: list[float]) -> list[float]:
    result = [0.0 for _ in range(len(vector))]
    for row in range(len(vector) - 1, -1, -1):
        total = sum(upper[row][col] * result[col] for col in range(row + 1, len(vector)))
        result[row] = (vector[row] - total) / upper[row][row]
    return result


def _transpose_lower(lower: list[list[float]]) -> list[list[float]]:
    size = len(lower)
    return [[lower[col][row] if col >= row else 0.0 for col in range(size)] for row in range(size)]


def _axis_values(limits: ParamLimits, axis_name: str, steps: int) -> list[float]:
    axis_min, axis_max = _axis_limits(limits, axis_name)
    if steps <= 1:
        return [axis_min]
    interval = (axis_max - axis_min) / (steps - 1)
    return [axis_min + interval * index for index in range(steps)]


def _axis_limits(limits: ParamLimits, axis_name: str) -> tuple[float, float]:
    if axis_name == "kp":
        return limits.kp_min, limits.kp_max
    if axis_name == "ki":
        return limits.ki_min, limits.ki_max
    return limits.kd_min, limits.kd_max


def _replace_axis(params: PIDParams, axis_name: str, value: float) -> PIDParams:
    if axis_name == "kp":
        return PIDParams(kp=value, ki=params.ki, kd=params.kd)
    if axis_name == "ki":
        return PIDParams(kp=params.kp, ki=value, kd=params.kd)
    return PIDParams(kp=params.kp, ki=params.ki, kd=value)
