"""Session workflows that orchestrate repeated tuning cycles."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pid_tuner_project_cli.adapters.llm_backend import propose_with_llm
from pid_tuner_project_cli.adapters.serial_device import capture_samples, send_pid
from pid_tuner_project_cli.core.analysis import analyze
from pid_tuner_project_cli.core.models import (
    PIDParams,
    SerialSettings,
    SessionRecord,
    TraceRecord,
    make_id,
    utc_now,
)
from pid_tuner_project_cli.core.simulation import simulate_pid_response
from pid_tuner_project_cli.core.tuning import build_heuristic_proposal
from pid_tuner_project_cli.core.workspace import WorkspaceStore
from pid_tuner_project_cli.errors import DeviceError, ValidationError


class SessionService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def list_sessions(self) -> list[SessionRecord]:
        return self.store.list_sessions()

    def start(
        self,
        *,
        profile_id: str,
        source: str,
        trace_id: str | None = None,
        target: float = 100.0,
        duration: float = 2.0,
        dt: float = 0.01,
        noise_std: float = 0.5,
        seed: int = 42,
        port: str | None = None,
        baudrate: int | None = None,
        count: int | None = None,
        capture_duration: float | None = None,
    ) -> SessionRecord:
        profile = self.store.get_profile(profile_id)
        source_config: dict[str, Any] = {}
        trace_ids: list[str] = []

        if source == "trace":
            if not trace_id:
                raise ValidationError("trace source requires --trace-id")
            trace = self.store.get_trace(trace_id)
            if trace.profile_id != profile_id:
                raise ValidationError("trace profile does not match session profile")
            trace_ids.append(trace_id)
            source_config["trace_id"] = trace_id
        elif source == "simulate":
            source_config.update(
                {
                    "target": target,
                    "duration": duration,
                    "dt": dt,
                    "noise_std": noise_std,
                    "seed": seed,
                }
            )
        elif source == "device":
            if count is None and capture_duration is None:
                raise ValidationError(
                    "device session 必须指定 --count 或 --capture-duration，避免无限等待。"
                )
            if count is not None and count <= 0:
                raise ValidationError("--count 必须大于 0。")
            if capture_duration is not None and capture_duration <= 0.0:
                raise ValidationError("--capture-duration 必须大于 0。")
            source_config.update(
                {
                    "port": port,
                    "baudrate": baudrate,
                    "count": count,
                    "capture_duration": capture_duration,
                }
            )
        else:
            raise ValidationError("source must be one of: trace, simulate, device")

        session = SessionRecord(
            id=make_id("session"),
            profile_id=profile_id,
            source=source,
            source_config=source_config,
            status="ready",
            created_at=utc_now(),
            updated_at=utc_now(),
            iteration_count=0,
            current_pid=profile.pid,
            trace_ids=trace_ids,
            proposal_ids=[],
            last_metrics=None,
        )
        self.store.save_session(session)
        return session

    def status(self, session_id: str) -> dict[str, object]:
        return self.store.get_session(session_id).to_dict()

    def iterate(
        self,
        session_id: str,
        *,
        cycles: int = 1,
        backend: str = "auto",
        apply: bool = False,
        dry_run: bool = False,
        push_device: bool = False,
    ) -> dict[str, object]:
        session = self.store.get_session(session_id)
        if cycles <= 0:
            raise ValidationError("cycles 必须大于 0。")
        if session.source == "device" and apply and not push_device:
            raise ValidationError(
                "Device sessions require --push-device when --apply is used."
            )
        config = self.store.load_config()
        current_pid = session.current_pid
        trace_ids = list(session.trace_ids)
        proposal_ids = list(session.proposal_ids)
        generated_traces: list[dict[str, object]] = []
        generated_proposals: list[dict[str, object]] = []
        last_metrics: dict[str, Any] | None = session.last_metrics
        status = session.status

        for cycle_index in range(cycles):
            trace, samples = self._materialize_cycle_trace(
                session=session,
                current_pid=current_pid,
                cycle_index=cycle_index,
                dry_run=dry_run,
            )
            profile = self.store.get_profile(session.profile_id)
            metrics = analyze(samples, output_limits=profile.output_limits)
            generated_traces.append(trace.to_dict())
            if trace.id not in trace_ids:
                trace_ids.append(trace.id)

            selected_backend = config.default_backend if backend == "auto" else backend
            if selected_backend == "llm":
                proposal = propose_with_llm(
                    profile=profile,
                    trace_id=trace.id,
                    current_pid=current_pid,
                    metrics=metrics,
                    samples=samples,
                    llm_settings=config.llm,
                    tuning_settings=config.tuning,
                )
            else:
                proposal = build_heuristic_proposal(
                    profile=profile,
                    trace_id=trace.id,
                    current_pid=current_pid,
                    metrics=metrics,
                    settings=config.tuning,
                )

            generated_proposals.append(proposal.to_dict())
            if not dry_run:
                self.store.save_proposal(proposal)
                proposal_ids.append(proposal.id)

            last_metrics = metrics.to_dict()
            if apply and not proposal.converged:
                if session.source == "device":
                    if not dry_run:
                        settings = self._session_serial_settings(session)
                        applied = send_pid(
                            settings,
                            loop_name=session.profile_id,
                            params=proposal.proposed_pid,
                            await_ack=True,
                        )
                        ack = applied.get("ack")
                        if not isinstance(ack, dict):
                            raise DeviceError("Device did not confirm the PID update.")
                        current_pid = PIDParams.from_dict(ack)
                else:
                    current_pid = proposal.proposed_pid
                if not dry_run:
                    status = "running"
            elif proposal.converged:
                status = "converged"

            if session.source == "trace":
                break

        result = {
            "session_id": session.id,
            "dry_run": dry_run,
            "status": status,
            "iteration_count": session.iteration_count + len(generated_proposals),
            "current_pid": current_pid.to_dict(),
            "generated_traces": generated_traces,
            "generated_proposals": generated_proposals,
        }

        if not dry_run:
            updated = replace(
                session,
                updated_at=utc_now(),
                status=status,
                iteration_count=session.iteration_count + len(generated_proposals),
                current_pid=current_pid,
                trace_ids=trace_ids,
                proposal_ids=proposal_ids,
                last_metrics=last_metrics,
            )
            self.store.save_session(updated)

        return result

    def _materialize_cycle_trace(
        self,
        *,
        session: SessionRecord,
        current_pid: PIDParams,
        cycle_index: int,
        dry_run: bool,
    ) -> tuple[TraceRecord, list]:
        if session.source == "trace":
            trace_id = session.source_config["trace_id"]
            trace = self.store.get_trace(trace_id)
            samples = self.store.load_trace_samples(trace_id)
            return trace, samples

        if session.source == "simulate":
            source = session.source_config
            samples = simulate_pid_response(
                current_pid,
                target=float(source.get("target", 100.0)),
                duration=float(source.get("duration", 2.0)),
                dt=float(source.get("dt", 0.01)),
                noise_std=float(source.get("noise_std", 0.5)),
                seed=int(source.get("seed", 42)) + session.iteration_count + cycle_index,
                output_limits=self.store.get_profile(session.profile_id).output_limits,
            )
            trace = self._persist_or_stub_trace(
                session=session,
                source="simulate",
                samples=samples,
                dry_run=dry_run,
                notes="Session iteration simulation",
            )
            return trace, samples

        if session.source == "device":
            settings = self._session_serial_settings(session)
            samples = capture_samples(
                settings,
                loop_name=session.profile_id,
                duration=self._optional_float(session.source_config.get("capture_duration")),
                count=self._optional_int(session.source_config.get("count")),
            )
            trace = self._persist_or_stub_trace(
                session=session,
                source="device",
                samples=samples,
                dry_run=dry_run,
                notes=f"Captured from {settings.port}",
            )
            return trace, samples

        raise ValidationError(f"Unsupported session source: {session.source}")

    def _persist_or_stub_trace(
        self,
        *,
        session: SessionRecord,
        source: str,
        samples: list,
        dry_run: bool,
        notes: str,
    ) -> TraceRecord:
        trace_id = make_id("trace")
        if dry_run:
            return TraceRecord(
                id=trace_id,
                profile_id=session.profile_id,
                source=source,
                csv_path="",
                created_at=utc_now(),
                sample_count=len(samples),
                notes=f"dry-run {notes}",
            )
        return self.store.save_trace(
            profile_id=session.profile_id,
            source=source,
            samples=samples,
            notes=notes,
            trace_id=trace_id,
        )

    def _session_serial_settings(self, session: SessionRecord) -> SerialSettings:
        config = self.store.load_config()
        port = session.source_config.get("port") or config.serial.port
        baudrate = session.source_config.get("baudrate") or config.serial.baudrate
        return SerialSettings(
            port=str(port),
            baudrate=int(baudrate),
            timeout=config.serial.timeout,
            encoding=config.serial.encoding,
        )

    @staticmethod
    def _optional_int(value: Any) -> int | None:
        if value is None:
            return None
        return int(value)

    @staticmethod
    def _optional_float(value: Any) -> float | None:
        if value is None:
            return None
        return float(value)
