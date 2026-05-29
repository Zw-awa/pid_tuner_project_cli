"""Device-facing workflows."""

from __future__ import annotations

from pid_tuner_project_cli.adapters.serial_device import (
    capture_samples,
    monitor_messages,
    probe,
    send_pid as send_pid_command,
)
from pid_tuner_project_cli.core.analysis import analyze
from pid_tuner_project_cli.core.models import PIDParams, SerialSettings, make_id
from pid_tuner_project_cli.core.protocol import format_pid_command
from pid_tuner_project_cli.core.workspace import WorkspaceStore


class DeviceService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def probe(self, settings: SerialSettings) -> dict[str, object]:
        return probe(settings)

    def monitor(
        self,
        settings: SerialSettings,
        *,
        seconds: float,
        max_messages: int,
    ) -> list[dict[str, object]]:
        return monitor_messages(settings, seconds=seconds, max_messages=max_messages)

    def capture(
        self,
        settings: SerialSettings,
        *,
        profile_id: str,
        duration: float | None,
        count: int | None,
        notes: str = "",
    ) -> dict[str, object]:
        samples = capture_samples(
            settings,
            loop_name=profile_id,
            duration=duration,
            count=count,
        )
        trace = self.store.save_trace(
            profile_id=profile_id,
            source="device",
            samples=samples,
            notes=notes or f"Captured from {settings.port}",
            trace_id=make_id("trace"),
        )
        return {
            "trace": trace.to_dict(),
            "metrics": analyze(samples).to_dict(),
        }

    def send_pid(
        self,
        settings: SerialSettings,
        *,
        profile_id: str,
        params: PIDParams,
        await_ack: bool,
        dry_run: bool,
    ) -> dict[str, object]:
        if dry_run:
            return {
                "dry_run": True,
                "command": format_pid_command(profile_id, params),
                "await_ack": await_ack,
            }
        payload = send_pid_command(
            settings,
            loop_name=profile_id,
            params=params,
            await_ack=await_ack,
        )
        payload["dry_run"] = False
        return payload
