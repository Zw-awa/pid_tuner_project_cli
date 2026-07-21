"""Proposal creation and application workflows."""

from __future__ import annotations

from dataclasses import replace

from pid_tuner_project_cli.adapters.llm_backend import propose_with_llm
from pid_tuner_project_cli.core.analysis import analyze
from pid_tuner_project_cli.core.protocol import format_pid_command
from pid_tuner_project_cli.core.tuning import build_heuristic_proposal, mark_applied
from pid_tuner_project_cli.core.workspace import WorkspaceStore
from pid_tuner_project_cli.core.models import WorkspaceConfig, utc_now
from pid_tuner_project_cli.errors import TuningError


class TuningService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def propose(self, *, trace_ids: list[str], backend: str = "auto") -> list[dict[str, object]]:
        config = self.store.load_config()
        proposals = []
        selected_backend = self._resolve_backend(backend, config)
        for trace_id in trace_ids:
            trace = self.store.get_trace(trace_id)
            profile = self.store.get_profile(trace.profile_id)
            samples = self.store.load_trace_samples(trace_id)
            metrics = analyze(samples, output_limits=profile.output_limits)
            if selected_backend == "llm":
                proposal = propose_with_llm(
                    profile=profile,
                    trace_id=trace_id,
                    current_pid=profile.pid,
                    metrics=metrics,
                    samples=samples,
                    llm_settings=config.llm,
                    tuning_settings=config.tuning,
                )
            else:
                proposal = build_heuristic_proposal(
                    profile=profile,
                    trace_id=trace_id,
                    current_pid=profile.pid,
                    metrics=metrics,
                    settings=config.tuning,
                )
            self.store.save_proposal(proposal)
            proposals.append(
                {
                    "proposal": proposal.to_dict(),
                    "serial_command": format_pid_command(profile.id, proposal.proposed_pid),
                }
            )
        return proposals

    def show(self, proposal_id: str) -> dict[str, object]:
        proposal = self.store.get_proposal(proposal_id)
        return {
            "proposal": proposal.to_dict(),
            "serial_command": format_pid_command(proposal.profile_id, proposal.proposed_pid),
        }

    def apply(self, proposal_id: str, *, dry_run: bool = False) -> dict[str, object]:
        proposal = self.store.get_proposal(proposal_id)
        profile = self.store.get_profile(proposal.profile_id)
        if proposal.applied:
            raise TuningError(
                f"Proposal '{proposal.id}' 已经应用过，不能重复应用。",
                hint="重新采集 trace 并生成新的 proposal。",
            )
        if profile.pid != proposal.current_pid:
            raise TuningError(
                "当前 profile PID 已发生变化，这条 proposal 已过期。",
                hint="不要覆盖较新的参数；请基于最新 profile 重新分析并生成 proposal。",
                details={
                    "profile_pid": profile.pid.to_dict(),
                    "proposal_base_pid": proposal.current_pid.to_dict(),
                },
            )
        if profile.limits.clamp(proposal.proposed_pid) != proposal.proposed_pid:
            raise TuningError(
                "Proposal 中的 PID 超出当前 profile 参数边界，已拒绝应用。"
            )
        updated_profile = replace(profile, pid=proposal.proposed_pid, updated_at=utc_now())

        payload = {
            "proposal_id": proposal.id,
            "profile_id": profile.id,
            "current_pid": profile.pid.to_dict(),
            "new_pid": proposal.proposed_pid.to_dict(),
            "serial_command": format_pid_command(profile.id, proposal.proposed_pid),
            "dry_run": dry_run,
        }
        if not dry_run:
            self.store.save_profile(updated_profile)
            self.store.save_proposal(mark_applied(proposal))
        return payload

    def _resolve_backend(self, backend: str, config: WorkspaceConfig) -> str:
        if backend == "auto":
            return "llm" if config.default_backend == "llm" else "heuristic"
        return backend
