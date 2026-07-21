"""Beginner-friendly workflows that combine several low-level commands."""

from __future__ import annotations

from pid_tuner_project_cli.core.workspace import WorkspaceStore
from pid_tuner_project_cli.services.trace_service import TraceService
from pid_tuner_project_cli.services.tuning_service import TuningService
from pid_tuner_project_cli.services.workspace_service import WorkspaceService


class OnboardingService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def quickstart(
        self,
        *,
        profile_id: str,
        target: float,
        duration: float,
        dt: float,
        noise_std: float,
        seed: int,
    ) -> dict[str, object]:
        created_workspace = not self.store.exists()
        if created_workspace:
            WorkspaceService(self.store).init()

        trace_service = TraceService(self.store)
        tuning_service = TuningService(self.store)
        traces = trace_service.simulate(
            profile_id=profile_id,
            count=1,
            target=target,
            duration=duration,
            dt=dt,
            noise_std=noise_std,
            seed=seed,
        )
        trace = traces[0]
        analysis = trace_service.analyze_traces([trace.id])[0]
        proposal = tuning_service.propose(
            trace_ids=[trace.id],
            backend="heuristic",
        )[0]
        proposal_id = str(proposal["proposal"]["id"])
        return {
            "workspace_created": created_workspace,
            "workspace": str(self.store.root),
            "profile": profile_id,
            "trace": trace.to_dict(),
            "metrics": analysis["metrics"],
            "proposal": proposal["proposal"],
            "serial_command_preview": proposal["serial_command"],
            "next_steps": [
                f"pid-tuner tune show {proposal_id}",
                f"pid-tuner tune apply {proposal_id} --dry-run",
                "pid-tuner doctor",
            ],
            "safety_note": "本流程只修改本地工作区，不会连接 MCU，也不会下发参数。",
        }
