"""Workspace and profile services."""

from __future__ import annotations

import codecs
from dataclasses import replace
import math
import os
from pathlib import Path
import platform
import re
import sys

from pid_tuner_project_cli.core.models import (
    PIDParams,
    ParamLimits,
    Profile,
    TargetMetrics,
    WorkspaceConfig,
    utc_now,
)
from pid_tuner_project_cli.core.workspace import WorkspaceStore
from pid_tuner_project_cli.errors import ValidationError


class WorkspaceService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def init(self, *, force: bool = False) -> dict[str, object]:
        config = self.store.ensure_initialized(force=force)
        return {
            "root": str(self.store.root),
            "config": config.to_dict(),
            "profiles": [profile.to_dict() for profile in self.store.list_profiles()],
        }

    def status(self) -> dict[str, object]:
        return self.store.status()

    def doctor(self) -> dict[str, object]:
        initialized = self.store.exists()
        config = self.store.load_config() if initialized else WorkspaceConfig()
        serial_installed = _module_available("serial")
        openai_installed = _module_available("openai")
        api_key_set = bool(os.environ.get(config.llm.api_key_env, "").strip())
        serial_ports = _serial_ports() if serial_installed else []
        checks = [
            _check(
                "python",
                sys.version_info >= (3, 10),
                f"Python {platform.python_version()}",
                "请安装 Python 3.10 或更高版本。",
                required=True,
            ),
            _check(
                "workspace",
                initialized,
                "工作区已初始化" if initialized else "工作区尚未初始化",
                "运行 `pid-tuner init` 创建工作区。",
                required=True,
            ),
            _check(
                "workspace_writable",
                _path_is_writable(self.store.root),
                f"工作区路径可写：{self.store.root}",
                "请选择有写入权限的目录，并通过 `--workspace <目录>` 指定。",
                required=True,
            ),
            _check(
                "pyserial",
                serial_installed,
                "pyserial 已安装" if serial_installed else "pyserial 未安装",
                '需要连接 MCU 时运行 `python -m pip install -e ".[device]"`。',
                required=False,
            ),
            _check(
                "serial_ports",
                bool(serial_ports),
                (
                    "检测到串口：" + ", ".join(item["device"] for item in serial_ports)
                    if serial_ports
                    else "未检测到可用串口"
                ),
                "检查 USB 串口/ST-Link 驱动、数据线和设备管理器。",
                required=False,
            ),
            _check(
                "openai",
                openai_installed,
                "OpenAI 兼容客户端已安装" if openai_installed else "LLM 可选依赖未安装",
                '需要 LLM 建议时运行 `python -m pip install -e ".[llm]"`。',
                required=False,
            ),
            _check(
                "llm_api_key",
                api_key_set,
                (
                    f"环境变量 {config.llm.api_key_env} 已设置"
                    if api_key_set
                    else f"环境变量 {config.llm.api_key_env} 未设置"
                ),
                "只有使用 `--backend llm` 或 `bayes_llm` 时才需要 API key。",
                required=False,
            ),
        ]
        required_failures = [
            item for item in checks if item["required"] and item["status"] != "ok"
        ]
        next_steps: list[str] = []
        if not initialized:
            next_steps.append("pid-tuner init")
        else:
            next_steps.append("pid-tuner quickstart")
        if serial_installed:
            next_steps.append("pid-tuner ports")
        else:
            next_steps.append('python -m pip install -e ".[device]"')
        return {
            "overall": "action_required" if required_failures else "ready",
            "root": str(self.store.root),
            "initialized": initialized,
            "checks": checks,
            "serial_ports": serial_ports,
            "next_steps": next_steps,
        }


class ConfigService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def show(self) -> dict[str, object]:
        return self.store.load_config().to_dict()

    def set_serial(
        self,
        *,
        port: str | None,
        baudrate: int | None,
        timeout: float | None,
        encoding: str | None,
    ) -> dict[str, object]:
        config = self.store.load_config()
        current = config.serial
        if all(value is None for value in (port, baudrate, timeout, encoding)):
            raise ValidationError("至少提供一个串口配置项。")
        resolved_port = current.port if port is None else port.strip()
        resolved_baudrate = current.baudrate if baudrate is None else baudrate
        resolved_timeout = current.timeout if timeout is None else timeout
        resolved_encoding = current.encoding if encoding is None else encoding.strip()
        if not resolved_port:
            raise ValidationError("串口名称不能为空，例如 Windows 上的 COM3。")
        if resolved_baudrate <= 0:
            raise ValidationError("baudrate 必须大于 0。")
        if not math.isfinite(resolved_timeout) or resolved_timeout <= 0.0:
            raise ValidationError("timeout 必须是大于 0 的有限数值。")
        try:
            codecs.lookup(resolved_encoding)
        except LookupError as exc:
            raise ValidationError(f"未知字符编码：{resolved_encoding}") from exc
        updated_serial = replace(
            current,
            port=resolved_port,
            baudrate=resolved_baudrate,
            timeout=resolved_timeout,
            encoding=resolved_encoding,
        )
        updated_config = replace(config, serial=updated_serial)
        self.store.save_config(updated_config)
        return updated_serial.__dict__.copy()


class ProfileService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def list_profiles(self) -> list[Profile]:
        return self.store.list_profiles()

    def show_profile(self, profile_id: str) -> Profile:
        return self.store.get_profile(profile_id)

    def create_profile(
        self,
        *,
        profile_id: str,
        name: str,
        description: str,
        kp: float,
        ki: float,
        kd: float,
        kp_min: float,
        kp_max: float,
        ki_min: float,
        ki_max: float,
        kd_min: float,
        kd_max: float,
        max_overshoot_pct: float,
        max_settling_time_s: float,
        max_sse_pct: float,
        output_min: float | None = None,
        output_max: float | None = None,
    ) -> Profile:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", profile_id):
            raise ValidationError(
                "profile_id 只能包含字母、数字、下划线、点和连字符，长度不超过 32。"
            )
        existing = {profile.id for profile in self.store.list_profiles()}
        if profile_id in existing:
            raise ValidationError(f"Profile '{profile_id}' already exists.")
        pid_values = (kp, ki, kd)
        limit_values = (kp_min, kp_max, ki_min, ki_max, kd_min, kd_max)
        target_values = (max_overshoot_pct, max_settling_time_s, max_sse_pct)
        if not all(math.isfinite(value) for value in (*pid_values, *limit_values, *target_values)):
            raise ValidationError("PID、参数边界和目标指标必须是有限数值。")
        if kp_min >= kp_max or ki_min >= ki_max or kd_min >= kd_max:
            raise ValidationError("每组参数边界都必须满足 min < max。")
        if not (kp_min <= kp <= kp_max and ki_min <= ki <= ki_max and kd_min <= kd <= kd_max):
            raise ValidationError("初始 PID 必须位于对应的参数边界内。")
        if any(value < 0.0 for value in target_values):
            raise ValidationError("目标指标不能小于 0。")
        if (output_min is None) != (output_max is None):
            raise ValidationError("output_min and output_max must be provided together")
        if output_min is not None and output_max is not None:
            if not math.isfinite(output_min) or not math.isfinite(output_max):
                raise ValidationError("output limits must be finite")
            if output_min >= output_max:
                raise ValidationError("output_min must be less than output_max")

        profile = Profile(
            id=profile_id,
            name=name,
            description=description,
            pid=PIDParams(kp=kp, ki=ki, kd=kd),
            limits=ParamLimits(kp_min, kp_max, ki_min, ki_max, kd_min, kd_max),
            targets=TargetMetrics(
                max_overshoot_pct,
                max_settling_time_s,
                max_sse_pct,
            ),
            created_at=utc_now(),
            updated_at=utc_now(),
            output_limits=(
                (output_min, output_max)
                if output_min is not None and output_max is not None
                else None
            ),
        )
        self.store.save_profile(profile)
        return profile


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def _serial_ports() -> list[dict[str, str]]:
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [
        {
            "device": item.device,
            "description": item.description or "",
            "hwid": item.hwid or "",
        }
        for item in list_ports.comports()
    ]


def _path_is_writable(path: Path) -> bool:
    candidate = path
    while not candidate.exists() and candidate.parent != candidate:
        candidate = candidate.parent
    return candidate.exists() and os.access(candidate, os.W_OK)


def _check(
    check_id: str,
    ok: bool,
    message: str,
    hint: str,
    *,
    required: bool,
) -> dict[str, object]:
    return {
        "id": check_id,
        "status": "ok" if ok else ("error" if required else "warning"),
        "required": required,
        "message": message,
        "hint": None if ok else hint,
    }
