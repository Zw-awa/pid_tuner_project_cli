from __future__ import annotations

import unittest

from pid_tuner_cli.core.analysis import analyze
from pid_tuner_cli.core.models import (
    PIDParams,
    ParamLimits,
    Profile,
    TargetMetrics,
    TuningSettings,
)
from pid_tuner_cli.core.simulation import simulate_pid_response
from pid_tuner_cli.core.tuning import build_heuristic_proposal, validate_change


class CoreDomainTests(unittest.TestCase):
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
