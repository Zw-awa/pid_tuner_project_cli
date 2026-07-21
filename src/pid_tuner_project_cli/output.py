"""CLI output helpers."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
import json
from typing import Any


def print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(_normalize(payload), indent=2, ensure_ascii=False))


def render_human(command_key: str, payload: Any) -> None:
    if command_key == "workspace.init":
        print("工作区已就绪。")
        print(f"位置: {payload['root']}")
        print(f"预置 profile: {', '.join(item['id'] for item in payload['profiles'])}")
        print("下一步: pid-tuner quickstart")
        return

    if command_key == "workspace.status":
        for key, value in payload.items():
            print(f"{key}: {value}")
        return

    if command_key == "workspace.doctor":
        print(f"环境状态: {payload['overall']}")
        print(f"工作区: {payload['root']}")
        for item in payload["checks"]:
            symbol = {"ok": "[OK]", "warning": "[提示]", "error": "[需处理]"}[item["status"]]
            print(f"{symbol} {item['message']}")
            if item.get("hint"):
                print(f"       {item['hint']}")
        print("建议下一步:")
        for command in payload["next_steps"]:
            print(f"  {command}")
        return

    if command_key == "quickstart":
        print("快速体验已完成：仿真 -> 数据分析 -> 启发式参数建议。")
        print(f"工作区: {payload['workspace']}")
        print(f"profile: {payload['profile']}")
        print(f"trace: {payload['trace']['id']}")
        print(f"proposal: {payload['proposal']['id']}")
        metrics = payload["metrics"]
        print(
            "指标: "
            f"超调={metrics['overshoot_pct']:.3f}% "
            f"调节时间={metrics['settling_time_s']:.3f}s "
            f"稳态误差={metrics['steady_state_error_pct']:.3f}% "
            f"饱和={metrics['is_saturated']}"
        )
        print(f"当前 PID: {payload['proposal']['current_pid']}")
        print(f"建议 PID: {payload['proposal']['proposed_pid']}")
        print(f"说明: {payload['proposal']['reason']}")
        print(f"安全提示: {payload['safety_note']}")
        print("下一步可以运行:")
        for command in payload["next_steps"]:
            print(f"  {command}")
        return

    if command_key in {"config.show", "config.serial"}:
        if command_key == "config.serial":
            print("默认串口配置已保存。")
        print_json(payload)
        return

    if command_key == "device.ports":
        if not payload:
            print("没有检测到串口。请检查驱动、数据线和设备管理器。")
            return
        for item in payload:
            description = f" | {item['description']}" if item["description"] else ""
            print(f"{item['device']}{description}")
        return

    if command_key == "profile.list":
        for profile in payload:
            print(
                f"{profile.id}: {profile.name} | "
                f"Kp={profile.pid.kp:.4f} Ki={profile.pid.ki:.4f} Kd={profile.pid.kd:.4f}"
            )
        return

    if command_key in {"profile.show", "profile.create"}:
        print(f"id: {payload.id}")
        print(f"name: {payload.name}")
        print(f"description: {payload.description}")
        print(f"pid: {payload.pid.to_dict()}")
        print(f"limits: {payload.limits}")
        print(f"targets: {payload.targets}")
        return

    if command_key in {"trace.import", "trace.simulate"}:
        for item in payload:
            print(
                f"{item.id}: profile={item.profile_id} source={item.source} "
                f"samples={item.sample_count}"
            )
        return

    if command_key == "trace.list":
        for item in payload:
            print(
                f"{item.id}: profile={item.profile_id} source={item.source} "
                f"samples={item.sample_count}"
            )
        return

    if command_key == "trace.show":
        trace = payload["trace"]
        print(
            f"{trace['id']}: profile={trace['profile_id']} source={trace['source']} "
            f"samples={trace['sample_count']}"
        )
        for key, value in payload["metrics"].items():
            print(f"  {key}: {value}")
        return

    if command_key in {"analyze.trace", "analyze.file", "report.trace"}:
        items = payload if isinstance(payload, list) else payload["items"]
        for item in items:
            header = item.get("file") or item["trace"]["id"]
            print(header)
            for line in item["summary_lines"]:
                print(f"  {line}")
        return

    if command_key in {"tune.propose", "tune.show"}:
        items = payload if isinstance(payload, list) else [payload]
        for item in items:
            proposal = item["proposal"]
            print(
                f"{proposal['id']}: trace={proposal['trace_id']} "
                f"backend={proposal['backend']} converged={proposal['converged']}"
            )
            print(f"  reason: {proposal['reason']}")
            print(f"  current: {proposal['current_pid']}")
            print(f"  proposed: {proposal['proposed_pid']}")
            print(f"  serial: {item['serial_command']}")
        return

    if command_key == "tune.apply":
        print(f"proposal: {payload['proposal_id']}")
        print(f"profile: {payload['profile_id']}")
        print(f"dry_run: {payload['dry_run']}")
        print(f"current: {payload['current_pid']}")
        print(f"new: {payload['new_pid']}")
        print(f"serial: {payload['serial_command']}")
        return

    if command_key == "session.list":
        for item in payload:
            print(
                f"{item.id}: profile={item.profile_id} source={item.source} "
                f"status={item.status} iterations={item.iteration_count}"
            )
        return

    if command_key in {"session.start", "session.status"}:
        for key, value in payload.items():
            print(f"{key}: {value}")
        return

    if command_key == "session.iterate":
        print(f"session: {payload['session_id']}")
        print(f"status: {payload['status']}")
        print(f"dry_run: {payload['dry_run']}")
        print(f"iterations: {payload['iteration_count']}")
        print(f"current_pid: {payload['current_pid']}")
        print(f"generated traces: {len(payload['generated_traces'])}")
        print(f"generated proposals: {len(payload['generated_proposals'])}")
        return

    if command_key == "optimize.list":
        for item in payload:
            print(
                f"{item['id']}: profile={item['profile_id']} mode={item['mode']} "
                f"strategy={item['strategy']} status={item['status']} "
                f"iterations={item['completed_iterations']}/{item['iteration_budget']}"
            )
        return

    if command_key == "optimize.run":
        run = payload["run"]
        print(f"run: {run['id']}")
        print(f"profile: {run['profile_id']}")
        print(f"mode: {run['mode']}")
        print(f"strategy: {run['strategy']}")
        print(f"status: {run['status']}")
        print(f"iterations: {payload['trial_count']}")
        print(f"best_pid: {run['best_pid']}")
        print(f"best_score: {run['best_score']}")
        print(f"output_dir: {payload['output_dir']}")
        for key, value in run["artifact_paths"].items():
            print(f"{key}: {value}")
        return

    if command_key == "optimize.show":
        print(f"run: {payload['run']['id']}")
        print(f"status: {payload['run']['status']}")
        print(f"profile: {payload['run']['profile_id']}")
        print(f"mode: {payload['run']['mode']}")
        print(f"strategy: {payload['run']['strategy']}")
        print(f"trials: {payload['trial_count']}")
        print(f"best_pid: {payload['run']['best_pid']}")
        print(f"output_dir: {payload['run']['output_dir']}")
        return

    if command_key == "device.monitor":
        for item in payload:
            validity = "" if item.get("valid", True) else " [格式无效]"
            print(
                f"{item['type']}: loop={item['loop']} "
                f"request={item.get('request_id')} payload={item['payload']}{validity}"
            )
        return

    if command_key == "device.verify":
        print(f"设备验证结果: {payload['overall']}")
        print(f"profile: {payload['profile']}")
        for item in payload["checks"]:
            symbol = {
                "ok": "[OK]",
                "warning": "[提示]",
                "not_tested": "[未测试]",
            }[item["status"]]
            print(f"{symbol} {item['message']}")
        inspection = payload["inspection"]
        print(
            f"采样: {inspection['valid_samples']} 个，"
            f"时间 {inspection['first_timestamp']:.3f} -> "
            f"{inspection['last_timestamp']:.3f}s"
        )
        if inspection["sample_rate_hz"] is not None:
            print(f"估算采样率: {inspection['sample_rate_hz']:.2f} Hz")
        print(f"协议 v2 写入确认: {payload['protocol_v2_confirmed']}")
        print(f"安全提示: {payload['safety_note']}")
        return

    if command_key in {"device.probe", "device.capture", "device.send-pid", "report.session"}:
        print_json(payload)
        return

    if command_key == "report.export-c":
        if payload["saved_to"]:
            print(f"saved_to: {payload['saved_to']}")
        print(payload["code"])
        return

    print_json({"data": payload})


def _normalize(value: Any) -> Any:
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return _normalize(value.to_dict())
    if is_dataclass(value):
        return _normalize(asdict(value))
    if isinstance(value, dict):
        return {str(key): _normalize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]
    return value
