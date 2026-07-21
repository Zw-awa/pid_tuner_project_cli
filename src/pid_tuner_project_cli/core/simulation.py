"""Synthetic PID response generation."""

from __future__ import annotations

import math
import random

from pid_tuner_project_cli.core.models import DataSample, PIDParams


def simulate_pid_response(
    pid: PIDParams,
    *,
    target: float = 100.0,
    dt: float = 0.01,
    duration: float = 2.0,
    noise_std: float = 0.5,
    seed: int = 42,
    output_limits: tuple[float, float] | None = None,
) -> list[DataSample]:
    if not all(math.isfinite(value) for value in (pid.kp, pid.ki, pid.kd)):
        raise ValueError("PID parameters must be finite")
    if not math.isfinite(target):
        raise ValueError("target must be finite")
    if not math.isfinite(dt) or dt <= 0.0:
        raise ValueError("dt must be a finite value greater than zero")
    if not math.isfinite(duration) or duration <= 0.0:
        raise ValueError("duration must be a finite value greater than zero")
    if not math.isfinite(noise_std) or noise_std < 0.0:
        raise ValueError("noise_std must be a finite value greater than or equal to zero")
    n_steps = max(1, int(duration / dt))
    if n_steps > 1_000_000:
        raise ValueError("simulation exceeds the 1,000,000 sample safety limit")
    if output_limits is None:
        output_min, output_max = -1000.0, 1000.0
    else:
        output_min, output_max = output_limits
        if (
            not math.isfinite(output_min)
            or not math.isfinite(output_max)
            or output_min >= output_max
        ):
            raise ValueError("output_limits must be finite and ordered min, max")
    plant_tau = 0.1
    plant_gain = 1.0
    actual = 0.0
    integral = 0.0
    previous_error = 0.0
    samples: list[DataSample] = []
    rng = random.Random(seed)

    for index in range(n_steps):
        timestamp = index * dt
        error = target - actual
        integral += error * dt
        derivative = (error - previous_error) / dt if dt > 0 else 0.0
        output = pid.kp * error + pid.ki * integral + pid.kd * derivative
        output = max(output_min, min(output_max, output))

        samples.append(
            DataSample(
                timestamp=timestamp,
                target=target,
                actual=actual,
                error=error,
                output=output,
            )
        )

        delta_actual = ((plant_gain * output) - actual) / plant_tau * dt
        actual += delta_actual + rng.gauss(0.0, noise_std) * dt
        previous_error = error

    return samples
