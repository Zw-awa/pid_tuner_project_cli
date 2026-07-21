"""Device-facing workflows."""

from __future__ import annotations

from pid_tuner_project_cli.adapters.serial_device import (
    capture_samples,
    inspect_telemetry,
    list_serial_ports,
    monitor_messages,
    probe,
    send_pid as send_pid_command,
)
from pid_tuner_project_cli.core.analysis import DataQualityError, analyze
from pid_tuner_project_cli.core.models import PIDParams, SerialSettings, make_id
from pid_tuner_project_cli.core.protocol import format_pid_command
from pid_tuner_project_cli.core.workspace import WorkspaceStore
from pid_tuner_project_cli.errors import DeviceError


class DeviceService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def probe(self, settings: SerialSettings) -> dict[str, object]:
        return probe(settings)

    def list_ports(self) -> list[dict[str, str]]:
        return list_serial_ports()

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
        profile = self.store.get_profile(profile_id)
        samples = capture_samples(
            settings,
            loop_name=profile_id,
            duration=duration,
            count=count,
        )
        metrics = analyze(samples, output_limits=profile.output_limits)
        trace = self.store.save_trace(
            profile_id=profile_id,
            source="device",
            samples=samples,
            notes=notes or f"Captured from {settings.port}",
            trace_id=make_id("trace"),
        )
        return {
            "trace": trace.to_dict(),
            "metrics": metrics.to_dict(),
        }

    def verify(
        self,
        settings: SerialSettings,
        *,
        profile_id: str,
        seconds: float,
        sample_count: int,
        test_write: bool,
    ) -> dict[str, object]:
        profile = self.store.get_profile(profile_id)
        inspection, samples = inspect_telemetry(
            settings,
            loop_name=profile_id,
            seconds=seconds,
            sample_count=sample_count,
        )
        try:
            metrics = analyze(
                samples,
                min_samples=sample_count,
                output_limits=profile.output_limits,
            )
        except DataQualityError as exc:
            raise DeviceError(
                f"设备 DATA 未通过质量检查：{exc}",
                hint="先修复固件时间戳、采样周期或 error 字段，再进行参数下发。",
                details={"loop": profile_id, "port": settings.port},
            ) from exc

        write_result: dict[str, object] = {
            "attempted": False,
            "confirmed": False,
            "note": "只读验证不会发送 PID；使用 --test-write 才会测试协议 v2 ACK。",
        }
        if test_write:
            applied = send_pid_command(
                settings,
                loop_name=profile_id,
                params=profile.pid,
                await_ack=True,
            )
            write_result = {
                "attempted": True,
                "confirmed": applied.get("ack") is not None,
                "request_id": applied.get("request_id"),
                "ack": applied.get("ack"),
                "note": "已发送当前相同 PID，并收到严格匹配的协议 v2 ACK。",
            }

        checks = [
            {
                "id": "ready",
                "status": "ok" if inspection["ready_seen"] else "warning",
                "message": (
                    "检测到匹配的 INFO:READY"
                    if inspection["ready_seen"]
                    else "未看到 INFO:READY；设备可能在打开串口前已经启动"
                ),
            },
            {
                "id": "telemetry",
                "status": "ok",
                "message": f"收到 {inspection['valid_samples']} 个有效 DATA:{profile_id} 样本",
            },
            {
                "id": "framing",
                "status": "warning" if inspection["invalid_data"] else "ok",
                "message": (
                    f"同时发现 {inspection['invalid_data']} 条格式无效的 DATA"
                    if inspection["invalid_data"]
                    else "未发现格式无效的 DATA"
                ),
            },
            {
                "id": "data_quality",
                "status": "ok",
                "message": "时间戳、有限数值、采样间隔和 error 字段检查通过",
            },
            {
                "id": "protocol_v2_write",
                "status": "ok" if write_result["confirmed"] else "not_tested",
                "message": (
                    "协议 v2 写入与 ACK 关联检查通过"
                    if write_result["confirmed"]
                    else "协议 v2 写入未测试（默认只读）"
                ),
            },
        ]
        has_warnings = any(item["status"] == "warning" for item in checks)
        return {
            "overall": "verified_with_warnings" if has_warnings else "verified",
            "read_only": not test_write,
            "profile": profile_id,
            "inspection": inspection,
            "metrics": metrics.to_dict(),
            "write_test": write_result,
            "protocol_v2_confirmed": bool(write_result["confirmed"]),
            "checks": checks,
            "safety_note": (
                "未向设备发送任何参数。"
                if not test_write
                else "写入测试会重新应用当前相同 PID；实机时仍应关闭执行器或确保机械安全。"
            ),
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
