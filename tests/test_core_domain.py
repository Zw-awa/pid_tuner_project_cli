from __future__ import annotations

import unittest
from pathlib import Path

from pid_tuner_project_cli.core.analysis import DataQualityError, analyze, parse_csv_data
from pid_tuner_project_cli.core.models import (
    OptimizationSettings,
    OptimizationTrial,
    OptimizationWeights,
    PIDParams,
    ParamLimits,
    PerformanceMetrics,
    Profile,
    TargetMetrics,
    TuningSettings,
    utc_now,
)
from pid_tuner_project_cli.core.optimization import GaussianProcessSurrogate, score_metrics
from pid_tuner_project_cli.core.simulation import simulate_pid_response
from pid_tuner_project_cli.core.tuning import build_heuristic_proposal, validate_change


class CoreDomainTests(unittest.TestCase):
    def test_invalid_error_fixture_is_rejected(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "traces" / "invalid_error.csv"
        with self.assertRaisesRegex(DataQualityError, "target - actual"):
            analyze(parse_csv_data(fixture))

    def test_profile_output_limits_round_trip(self) -> None:
        profile = Profile(
            id="test",
            name="Test",
            description="",
            pid=PIDParams(1.0, 0.1, 0.05),
            limits=ParamLimits(0.1, 10.0, 0.0, 10.0, 0.0, 10.0),
            targets=TargetMetrics(5.0, 0.5, 1.0),
            output_limits=(-1000.0, 1000.0),
        )
        restored = Profile.from_dict(profile.to_dict())
        self.assertEqual(restored.output_limits, (-1000.0, 1000.0))

    def test_simulation_respects_profile_output_limits(self) -> None:
        samples = simulate_pid_response(
            PIDParams(10.0, 1.0, 1.0),
            output_limits=(-20.0, 20.0),
        )
        self.assertTrue(all(-20.0 <= sample.output <= 20.0 for sample in samples))

    def test_analysis_rejects_insufficient_and_invalid_samples(self) -> None:
        with self.assertRaisesRegex(DataQualityError, "insufficient samples"):
            analyze([])

        samples = simulate_pid_response(PIDParams(1.0, 0.1, 0.05))
        samples[5] = type(samples[5])(
            timestamp=samples[5].timestamp,
            target=samples[5].target,
            actual=samples[5].actual,
            error=float("nan"),
            output=samples[5].output,
        )
        with self.assertRaisesRegex(DataQualityError, "NaN"):
            analyze(samples)

    def test_saturation_prevents_target_match(self) -> None:
        samples = simulate_pid_response(PIDParams(1.0, 0.1, 0.05))
        saturated = [
            type(sample)(
                timestamp=sample.timestamp,
                target=sample.target,
                actual=sample.actual,
                error=sample.error,
                output=1.0,
            )
            for sample in samples
        ]
        metrics = analyze(saturated, output_limits=(-1.0, 1.0))
        self.assertTrue(metrics.is_saturated)
        self.assertFalse(metrics.meets_targets(TargetMetrics(1e9, 1e9, 1e9)))
    def test_simulation_and_analysis_produce_metrics(self) -> None:
        samples = simulate_pid_response(PIDParams(1.0, 0.1, 0.05))
        metrics = analyze(samples)

        self.assertEqual(metrics.data_points, len(samples))
        self.assertGreater(metrics.mean_abs_error, 0.0)
        self.assertGreaterEqual(metrics.settling_time_s, 0.0)

    def test_validate_change_clamps_ratio_and_limits(self) -> None:
        profile = Profile(
            id="test",
            name="Test",
            description="",
            pid=PIDParams(1.0, 0.1, 0.05),
            limits=ParamLimits(0.5, 1.5, 0.0, 0.2, 0.0, 0.2),
            targets=TargetMetrics(5.0, 1.0, 1.0),
        )
        constrained = validate_change(
            current=profile.pid,
            proposed=PIDParams(10.0, 10.0, 10.0),
            settings=TuningSettings(max_change_ratio=0.2),
            profile=profile,
        )

        self.assertAlmostEqual(constrained.kp, 1.2)
        self.assertAlmostEqual(constrained.ki, 0.12)
        self.assertAlmostEqual(constrained.kd, 0.06)

    def test_heuristic_proposal_increases_ki_for_large_sse(self) -> None:
        profile = Profile(
            id="test",
            name="Test",
            description="",
            pid=PIDParams(1.0, 0.1, 0.05),
            limits=ParamLimits(0.1, 10.0, 0.0, 10.0, 0.0, 10.0),
            targets=TargetMetrics(5.0, 0.5, 1.0),
        )
        samples = simulate_pid_response(profile.pid, duration=2.0)
        metrics = analyze(samples)

        proposal = build_heuristic_proposal(
            profile=profile,
            trace_id="trace_demo",
            current_pid=profile.pid,
            metrics=metrics,
            settings=TuningSettings(),
        )

        self.assertGreaterEqual(proposal.proposed_pid.ki, profile.pid.ki)
        self.assertIn("稳态误差", proposal.reason)

    def test_score_metrics_rewards_target_hit(self) -> None:
        targets = TargetMetrics(5.0, 0.5, 1.0)
        metrics = PerformanceMetrics(
            overshoot_pct=2.0,
            settling_time_s=0.2,
            steady_state_error_pct=0.3,
            rise_time_s=0.1,
            oscillation_count=1,
            peak_error=1.0,
            mean_abs_error=0.2,
            rms_error=0.25,
            is_diverging=False,
            is_saturated=False,
            data_points=100,
        )
        score, breakdown = score_metrics(metrics, targets, OptimizationWeights())

        self.assertLess(score, 1.0)
        self.assertLess(breakdown["target_bonus"], 0.0)

    def test_gaussian_surrogate_predicts_finite_values(self) -> None:
        profile = Profile(
            id="test",
            name="Test",
            description="",
            pid=PIDParams(1.0, 0.1, 0.05),
            limits=ParamLimits(0.1, 10.0, 0.0, 10.0, 0.0, 10.0),
            targets=TargetMetrics(5.0, 0.5, 1.0),
        )
        trials = [
            OptimizationTrial(
                id=f"trial_{index}",
                index=index,
                params=PIDParams(1.0 + index, 0.1 + index * 0.05, 0.05 + index * 0.02),
                candidate_source="bo_seed",
                strategy_phase="global_bo",
                created_at=utc_now(),
                score=1.0 + index * 0.2,
                score_breakdown={"overshoot": 0.1},
                metrics=analyze(simulate_pid_response(PIDParams(1.0, 0.1, 0.05))),
                trace_path="trace.csv",
            )
            for index in range(1, 4)
        ]
        surrogate = GaussianProcessSurrogate(
            settings=OptimizationSettings(),
            limits=profile.limits,
        )
        surrogate.fit(trials)
        mean, sigma = surrogate.predict(PIDParams(1.8, 0.2, 0.09))
        self.assertTrue(mean == mean)
        self.assertGreaterEqual(sigma, 0.0)
