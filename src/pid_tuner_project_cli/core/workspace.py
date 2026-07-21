"""Workspace persistence and seeded profiles."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pid_tuner_project_cli.core.analysis import parse_csv_data, write_csv_data
from pid_tuner_project_cli.core.models import (
    DataSample,
    OptimizationRun,
    OptimizationTrial,
    ParamLimits,
    PIDParams,
    Profile,
    SessionRecord,
    TargetMetrics,
    TraceRecord,
    TuningProposal,
    WorkspaceConfig,
    utc_now,
)
from pid_tuner_project_cli.errors import NotFoundError, WorkspaceError


def default_profiles() -> list[Profile]:
    now = utc_now()
    return [
        Profile(
            id="speed",
            name="速度环",
            description="电机速度闭环控制，目标值为编码器反馈的转速",
            pid=PIDParams(1.0, 0.1, 0.05),
            limits=ParamLimits(0.01, 50.0, 0.0, 20.0, 0.0, 10.0),
            targets=TargetMetrics(5.0, 0.5, 1.0),
            created_at=now,
            updated_at=now,
            output_limits=(-100.0, 100.0),
        ),
        Profile(
            id="steering",
            name="转向环",
            description="舵机或差速转向控制，目标值为方向偏差",
            pid=PIDParams(2.0, 0.0, 1.0),
            limits=ParamLimits(0.01, 100.0, 0.0, 10.0, 0.0, 50.0),
            targets=TargetMetrics(3.0, 0.3, 0.5),
            created_at=now,
            updated_at=now,
        ),
        Profile(
            id="position",
            name="位置环",
            description="位置或里程闭环控制，目标值为距离或累计脉冲",
            pid=PIDParams(0.5, 0.01, 0.2),
            limits=ParamLimits(0.001, 30.0, 0.0, 5.0, 0.0, 20.0),
            targets=TargetMetrics(2.0, 1.0, 0.5),
            created_at=now,
            updated_at=now,
        ),
        Profile(
            id="current",
            name="电流环",
            description="电机电流闭环控制，目标值为期望电流",
            pid=PIDParams(0.3, 0.5, 0.01),
            limits=ParamLimits(0.001, 10.0, 0.0, 50.0, 0.0, 5.0),
            targets=TargetMetrics(5.0, 0.01, 2.0),
            created_at=now,
            updated_at=now,
        ),
    ]


class WorkspaceStore:
    """File-backed workspace."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    @property
    def workspace_file(self) -> Path:
        return self.root / "workspace.json"

    @property
    def profiles_dir(self) -> Path:
        return self.root / "profiles"

    @property
    def traces_dir(self) -> Path:
        return self.root / "traces"

    @property
    def proposals_dir(self) -> Path:
        return self.root / "proposals"

    @property
    def sessions_dir(self) -> Path:
        return self.root / "sessions"

    @property
    def reports_dir(self) -> Path:
        return self.root / "reports"

    @property
    def optimization_runs_dir(self) -> Path:
        return self.root / "optimization_runs"

    @property
    def output_dir(self) -> Path:
        return self.root / "output"

    def exists(self) -> bool:
        return self.workspace_file.exists()

    def ensure_initialized(self, *, force: bool = False) -> WorkspaceConfig:
        self.root.mkdir(parents=True, exist_ok=True)
        for directory in (
            self.profiles_dir,
            self.traces_dir,
            self.proposals_dir,
            self.sessions_dir,
            self.reports_dir,
            self.optimization_runs_dir,
            self.output_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

        if self.workspace_file.exists() and not force:
            config = self.load_config()
        else:
            config = WorkspaceConfig()
            self.save_config(config)

        if force or not any(self.profiles_dir.glob("*.json")):
            for profile in default_profiles():
                self.save_profile(profile)

        return config

    def require_initialized(self) -> None:
        if not self.workspace_file.exists():
            raise WorkspaceError(
                f"Workspace is not initialized at {self.root}",
                hint="Run `pid_tuner_project_cli --workspace <path> workspace init` first.",
            )

    def load_config(self) -> WorkspaceConfig:
        self.require_initialized()
        return WorkspaceConfig.from_dict(self._read_json(self.workspace_file))

    def save_config(self, config: WorkspaceConfig) -> None:
        self._write_json(self.workspace_file, config.to_dict())

    def status(self) -> dict[str, Any]:
        self.require_initialized()
        return {
            "root": str(self.root),
            "workspace_file": str(self.workspace_file),
            "profile_count": len(list(self.profiles_dir.glob("*.json"))),
            "trace_count": len(list(self.traces_dir.glob("*.json"))),
            "proposal_count": len(list(self.proposals_dir.glob("*.json"))),
            "session_count": len(list(self.sessions_dir.glob("*.json"))),
            "report_count": len(list(self.reports_dir.glob("*"))),
            "optimization_run_count": len(list(self.optimization_runs_dir.glob("*.json"))),
            "output_count": len(list(self.output_dir.glob("*"))),
        }

    def list_profiles(self) -> list[Profile]:
        self.require_initialized()
        items = [
            Profile.from_dict(self._read_json(path))
            for path in self.profiles_dir.glob("*.json")
        ]
        return sorted(items, key=lambda item: item.id)

    def get_profile(self, profile_id: str) -> Profile:
        path = self.profiles_dir / f"{profile_id}.json"
        if not path.exists():
            raise NotFoundError(
                f"Profile '{profile_id}' does not exist.",
                hint="Run `pid_tuner_project_cli profile list` to inspect available profiles.",
            )
        return Profile.from_dict(self._read_json(path))

    def save_profile(self, profile: Profile) -> None:
        self._write_json(self.profiles_dir / f"{profile.id}.json", profile.to_dict())

    def save_trace(
        self,
        *,
        profile_id: str,
        source: str,
        samples: list[DataSample],
        notes: str = "",
        trace_id: str,
    ) -> TraceRecord:
        self.require_initialized()
        csv_path = self.traces_dir / f"{trace_id}.csv"
        meta_path = self.traces_dir / f"{trace_id}.json"
        write_csv_data(csv_path, samples)
        record = TraceRecord(
            id=trace_id,
            profile_id=profile_id,
            source=source,
            csv_path=str(csv_path.relative_to(self.root)),
            created_at=utc_now(),
            sample_count=len(samples),
            notes=notes,
        )
        self._write_json(meta_path, record.to_dict())
        return record

    def list_traces(self) -> list[TraceRecord]:
        self.require_initialized()
        items = [
            TraceRecord.from_dict(self._read_json(path))
            for path in self.traces_dir.glob("*.json")
        ]
        return sorted(items, key=lambda item: item.created_at)

    def get_trace(self, trace_id: str) -> TraceRecord:
        path = self.traces_dir / f"{trace_id}.json"
        if not path.exists():
            raise NotFoundError(
                f"Trace '{trace_id}' does not exist.",
                hint="Run `pid_tuner_project_cli trace list` to inspect available traces.",
            )
        return TraceRecord.from_dict(self._read_json(path))

    def load_trace_samples(self, trace_id: str) -> list[DataSample]:
        trace = self.get_trace(trace_id)
        csv_path = self.root / trace.csv_path
        return parse_csv_data(csv_path)

    def save_proposal(self, proposal: TuningProposal) -> None:
        self.require_initialized()
        self._write_json(self.proposals_dir / f"{proposal.id}.json", proposal.to_dict())

    def list_proposals(self) -> list[TuningProposal]:
        self.require_initialized()
        items = [
            TuningProposal.from_dict(self._read_json(path))
            for path in self.proposals_dir.glob("*.json")
        ]
        return sorted(items, key=lambda item: item.created_at)

    def get_proposal(self, proposal_id: str) -> TuningProposal:
        path = self.proposals_dir / f"{proposal_id}.json"
        if not path.exists():
            raise NotFoundError(
                f"Proposal '{proposal_id}' does not exist.",
                hint="Run `pid_tuner_project_cli tune propose ...` to create one first.",
            )
        return TuningProposal.from_dict(self._read_json(path))

    def save_session(self, session: SessionRecord) -> None:
        self.require_initialized()
        self._write_json(self.sessions_dir / f"{session.id}.json", session.to_dict())

    def list_sessions(self) -> list[SessionRecord]:
        self.require_initialized()
        items = [
            SessionRecord.from_dict(self._read_json(path))
            for path in self.sessions_dir.glob("*.json")
        ]
        return sorted(items, key=lambda item: item.created_at)

    def get_session(self, session_id: str) -> SessionRecord:
        path = self.sessions_dir / f"{session_id}.json"
        if not path.exists():
            raise NotFoundError(
                f"Session '{session_id}' does not exist.",
                hint="Run `pid_tuner_project_cli session list` to inspect available sessions.",
        )
        return SessionRecord.from_dict(self._read_json(path))

    def save_optimization_run(self, run: OptimizationRun) -> None:
        self.require_initialized()
        self._write_json(self.optimization_runs_dir / f"{run.id}.json", run.to_dict())

    def list_optimization_runs(self) -> list[OptimizationRun]:
        self.require_initialized()
        items = [
            OptimizationRun.from_dict(self._read_json(path))
            for path in self.optimization_runs_dir.glob("*.json")
        ]
        return sorted(items, key=lambda item: item.created_at)

    def get_optimization_run(self, run_id: str) -> OptimizationRun:
        path = self.optimization_runs_dir / f"{run_id}.json"
        if not path.exists():
            raise NotFoundError(
                f"Optimization run '{run_id}' does not exist.",
                hint="Run `pid_tuner_project_cli optimize list` to inspect available runs.",
            )
        return OptimizationRun.from_dict(self._read_json(path))

    def output_run_dir(self, run_id: str) -> Path:
        self.require_initialized()
        path = self.output_dir / run_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save_optimization_trials(
        self,
        run_id: str,
        trials: list[OptimizationTrial],
    ) -> Path:
        self.require_initialized()
        path = self.output_run_dir(run_id) / "trials.json"
        payload = {"run_id": run_id, "trials": [trial.to_dict() for trial in trials]}
        self._write_json(path, payload)
        return path

    def load_optimization_trials(self, run_id: str) -> list[OptimizationTrial]:
        path = self.output_run_dir(run_id) / "trials.json"
        if not path.exists():
            return []
        payload = self._read_json(path)
        return [OptimizationTrial.from_dict(item) for item in payload.get("trials", [])]

    def write_report(self, name: str, content: str) -> Path:
        self.require_initialized()
        path = self.reports_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def write_output_text(self, run_id: str, name: str, content: str) -> Path:
        path = self.output_run_dir(run_id) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def write_output_json(self, run_id: str, name: str, payload: dict[str, Any]) -> Path:
        path = self.output_run_dir(run_id) / name
        self._write_json(path, payload)
        return path

    def _read_json(self, path: Path) -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    def _write_json(self, path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
