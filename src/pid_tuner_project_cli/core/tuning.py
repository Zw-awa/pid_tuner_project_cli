"""Proposal generation and parameter validation."""

from __future__ import annotations

from dataclasses import replace

from pid_tuner_project_cli.core.models import (
    PIDParams,
    PerformanceMetrics,
    Profile,
    TuningProposal,
    TuningSettings,
    make_id,
    utc_now,
)


def validate_change(
    current: PIDParams,
    proposed: PIDParams,
    settings: TuningSettings,
    profile: Profile,
) -> PIDParams:
    max_ratio = settings.max_change_ratio

    def constrain(current_value: float, proposed_value: float, max_limit: float) -> float:
        if abs(current_value) < 1e-12:
            max_delta = max_limit * max_ratio
        else:
            max_delta = abs(current_value) * max_ratio
        delta = proposed_value - current_value
        if abs(delta) <= max_delta:
            return proposed_value
        return current_value + max_delta * (1 if delta > 0 else -1)

    constrained = PIDParams(
        kp=constrain(current.kp, proposed.kp, profile.limits.kp_max),
        ki=constrain(current.ki, proposed.ki, profile.limits.ki_max),
        kd=constrain(current.kd, proposed.kd, profile.limits.kd_max),
    )
    clamped = profile.limits.clamp(constrained)
    return PIDParams(
        kp=_snap_small_change(current.kp, clamped.kp, settings.min_change_threshold),
        ki=_snap_small_change(current.ki, clamped.ki, settings.min_change_threshold),
        kd=_snap_small_change(current.kd, clamped.kd, settings.min_change_threshold),
    )


def build_heuristic_proposal(
    *,
    profile: Profile,
    trace_id: str,
    current_pid: PIDParams,
    metrics: PerformanceMetrics,
    settings: TuningSettings,
    backend_label: str = "heuristic",
) -> TuningProposal:
    reasons: list[str] = []
    expectations: list[str] = []
    proposed = current_pid
    confidence = 0.55
    converged = metrics.meets_targets(profile.targets)

    if converged:
        reasons.append("当前响应已满足 profile 目标，保留当前参数。")
        expectations.append("保持稳定，不进行额外调整。")
    else:
        kp = current_pid.kp
        ki = current_pid.ki
        kd = current_pid.kd

        if metrics.is_diverging:
            kp *= 0.85
            ki *= 0.85
            kd *= 1.10
            reasons.append("误差有发散趋势，先整体收敛增益并增加阻尼。")
            expectations.append("抑制发散和高频抖动。")
            confidence = 0.80

        if metrics.overshoot_pct > profile.targets.max_overshoot_pct:
            kp *= 0.92
            kd *= 1.10
            reasons.append("超调超出目标，适度降低 Kp 并提高 Kd。")
            expectations.append("降低超调并改善阻尼。")
            confidence = max(confidence, 0.72)

        if metrics.oscillation_count > 3:
            kp *= 0.95
            ki *= 0.95
            kd *= 1.08
            reasons.append("振荡次数偏高，降低激进度并增强微分阻尼。")
            expectations.append("减少来回振荡。")
            confidence = max(confidence, 0.70)

        if (
            metrics.settling_time_s > profile.targets.max_settling_time_s
            and metrics.overshoot_pct <= profile.targets.max_overshoot_pct
        ):
            kp *= 1.10
            reasons.append("系统响应偏慢且超调可控，提高 Kp 以缩短调节时间。")
            expectations.append("更快靠近目标值。")
            confidence = max(confidence, 0.68)

        if metrics.steady_state_error_pct > profile.targets.max_sse_pct:
            ki *= 1.10
            reasons.append("稳态误差偏大，提高 Ki 帮助消除残余误差。")
            expectations.append("降低稳态误差。")
            confidence = max(confidence, 0.74)

        proposed = validate_change(
            current=current_pid,
            proposed=PIDParams(kp=kp, ki=ki, kd=kd),
            settings=settings,
            profile=profile,
        )

        if proposed == current_pid:
            reasons.append("启发式调整落在最小变化阈值以内，保持当前参数。")
            expectations.append("等待更多数据或切换更强的建议后端。")
            converged = True

    return TuningProposal(
        id=make_id("proposal"),
        profile_id=profile.id,
        trace_id=trace_id,
        backend=backend_label,
        created_at=utc_now(),
        current_pid=current_pid,
        proposed_pid=proposed,
        metrics=metrics,
        reason=" ".join(reasons) if reasons else "未触发启发式规则，保持当前参数。",
        confidence=min(confidence, 0.95),
        expected_improvement=" ".join(expectations),
        converged=converged,
    )


def mark_applied(proposal: TuningProposal) -> TuningProposal:
    return replace(proposal, applied=True)


def _snap_small_change(old: float, new: float, threshold: float) -> float:
    if abs(new - old) < threshold:
        return old
    return new
