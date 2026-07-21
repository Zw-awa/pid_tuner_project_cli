"""Serial device helpers for probing, capture, monitor, and parameter send."""

from __future__ import annotations

import time
from typing import Any

from pid_tuner_project_cli.core.models import DataSample, PIDParams, SerialSettings
from pid_tuner_project_cli.core.protocol import (
    format_pid_command,
    new_request_id,
    parse_line,
)
from pid_tuner_project_cli.errors import DeviceError


def list_serial_ports() -> list[dict[str, str]]:
    _import_serial()
    try:
        from serial.tools import list_ports
    except ImportError as exc:
        raise DeviceError(
            "当前 pyserial 安装不包含串口枚举功能。",
            hint="重新安装 pyserial：python -m pip install --upgrade pyserial",
        ) from exc
    return [
        {
            "device": item.device,
            "description": item.description or "",
            "hwid": item.hwid or "",
        }
        for item in list_ports.comports()
    ]


def probe(settings: SerialSettings) -> dict[str, Any]:
    _validate_serial_settings(settings)
    serial = _import_serial()
    try:
        conn = serial.serial_for_url(
            settings.port,
            baudrate=settings.baudrate,
            timeout=settings.timeout,
        )
        conn.close()
    except Exception as exc:
        raise DeviceError(
            f"Failed to open serial port {settings.port}: {exc}",
            details={"port": settings.port, "baudrate": settings.baudrate},
        ) from exc
    return {
        "port": settings.port,
        "baudrate": settings.baudrate,
        "timeout": settings.timeout,
        "status": "ok",
    }


def capture_samples(
    settings: SerialSettings,
    *,
    loop_name: str | None = None,
    duration: float | None = None,
    count: int | None = None,
) -> list[DataSample]:
    _validate_serial_settings(settings)
    if duration is None and count is None:
        raise DeviceError(
            "采集必须指定 --duration 或 --count，避免程序无限等待。",
            hint="首次联调可使用 `--count 100`。",
        )
    if duration is not None and (not _is_positive_finite(duration)):
        raise DeviceError("采集 duration 必须是大于 0 的有限数值。")
    if count is not None and count <= 0:
        raise DeviceError("采集 count 必须大于 0。")
    serial = _import_serial()
    samples: list[DataSample] = []
    start_time = time.time()
    try:
        with serial.serial_for_url(
            settings.port,
            baudrate=settings.baudrate,
            timeout=settings.timeout,
        ) as conn:
            while True:
                if duration is not None and time.time() - start_time >= duration:
                    break
                if count is not None and len(samples) >= count:
                    break

                raw = conn.readline()
                if not raw:
                    continue
                line = raw.decode(settings.encoding, errors="replace").strip()
                if not line:
                    continue
                message = parse_line(line)
                if message.msg_type != "DATA" or message.data_sample is None:
                    continue
                if loop_name and message.loop_name != loop_name:
                    continue
                samples.append(message.data_sample)
    except Exception as exc:
        raise DeviceError(
            f"Serial capture failed on {settings.port}: {exc}",
            details={"port": settings.port, "loop_name": loop_name},
        ) from exc

    if not samples:
        raise DeviceError(
            f"No samples captured from {settings.port}.",
            hint="Check the serial device, loop name, and timeout settings.",
        )
    return samples


def monitor_messages(
    settings: SerialSettings,
    *,
    seconds: float = 5.0,
    max_messages: int = 20,
) -> list[dict[str, Any]]:
    _validate_serial_settings(settings)
    if not _is_positive_finite(seconds):
        raise DeviceError("监听 seconds 必须是大于 0 的有限数值。")
    if max_messages <= 0:
        raise DeviceError("max_messages 必须大于 0。")
    serial = _import_serial()
    items: list[dict[str, Any]] = []
    deadline = time.time() + max(0.1, seconds)
    try:
        with serial.serial_for_url(
            settings.port,
            baudrate=settings.baudrate,
            timeout=settings.timeout,
        ) as conn:
            while time.time() < deadline and len(items) < max_messages:
                raw = conn.readline()
                if not raw:
                    continue
                line = raw.decode(settings.encoding, errors="replace").strip()
                if not line:
                    continue
                message = parse_line(line)
                items.append(
                    {
                        "type": message.msg_type,
                        "loop": message.loop_name,
                        "payload": message.payload,
                        "request_id": message.request_id,
                        "error_code": message.error_code,
                        "valid": (
                            message.msg_type != "UNKNOWN"
                            and not (
                                message.msg_type == "DATA"
                                and message.data_sample is None
                            )
                        ),
                    }
                )
    except Exception as exc:
        raise DeviceError(
            f"Serial monitor failed on {settings.port}: {exc}",
            details={"port": settings.port},
        ) from exc
    return items


def inspect_telemetry(
    settings: SerialSettings,
    *,
    loop_name: str,
    seconds: float = 5.0,
    sample_count: int = 20,
) -> tuple[dict[str, Any], list[DataSample]]:
    """Read enough telemetry to verify framing before any device write is attempted."""

    _validate_serial_settings(settings)
    if not _is_positive_finite(seconds):
        raise DeviceError("验证 seconds 必须是大于 0 的有限数值。")
    if sample_count < 10:
        raise DeviceError("验证至少需要 10 个 DATA 样本。")

    serial = _import_serial()
    samples: list[DataSample] = []
    ready_lines: list[str] = []
    invalid_data_count = 0
    other_loop_count = 0
    unknown_count = 0
    total_lines = 0
    deadline = time.monotonic() + seconds
    try:
        with serial.serial_for_url(
            settings.port,
            baudrate=settings.baudrate,
            timeout=settings.timeout,
        ) as conn:
            while time.monotonic() < deadline and len(samples) < sample_count:
                raw = conn.readline()
                if not raw:
                    continue
                line = raw.decode(settings.encoding, errors="replace").strip()
                if not line:
                    continue
                total_lines += 1
                ready_loop = _ready_loop(line)
                if ready_loop is not None:
                    if ready_loop == loop_name:
                        ready_lines.append(line)
                    else:
                        other_loop_count += 1
                    continue

                message = parse_line(line)
                if message.msg_type == "DATA":
                    if message.loop_name != loop_name:
                        other_loop_count += 1
                    elif message.data_sample is None:
                        invalid_data_count += 1
                    else:
                        samples.append(message.data_sample)
                elif message.msg_type == "UNKNOWN":
                    unknown_count += 1
    except DeviceError:
        raise
    except Exception as exc:
        raise DeviceError(
            f"设备验证期间串口读取失败：{exc}",
            details={"port": settings.port, "loop": loop_name},
        ) from exc

    if len(samples) < sample_count:
        raise DeviceError(
            f"验证超时：只收到 {len(samples)}/{sample_count} 个有效 DATA 样本。",
            hint="检查 loop 名称、遥测周期、波特率和固件主循环；必要时延长 --seconds。",
            details={
                "port": settings.port,
                "loop": loop_name,
                "valid_samples": len(samples),
                "invalid_data": invalid_data_count,
                "other_loop_lines": other_loop_count,
                "unknown_lines": unknown_count,
            },
        )

    first_timestamp = samples[0].timestamp
    last_timestamp = samples[-1].timestamp
    elapsed = last_timestamp - first_timestamp
    sample_rate_hz = (len(samples) - 1) / elapsed if elapsed > 0.0 else None
    return (
        {
            "port": settings.port,
            "baudrate": settings.baudrate,
            "loop": loop_name,
            "ready_seen": bool(ready_lines),
            "ready_line": ready_lines[-1] if ready_lines else None,
            "valid_samples": len(samples),
            "invalid_data": invalid_data_count,
            "other_loop_lines": other_loop_count,
            "unknown_lines": unknown_count,
            "total_lines": total_lines,
            "first_timestamp": first_timestamp,
            "last_timestamp": last_timestamp,
            "sample_rate_hz": sample_rate_hz,
        },
        samples,
    )


def send_pid(
    settings: SerialSettings,
    *,
    loop_name: str,
    params: PIDParams,
    await_ack: bool = True,
    ack_timeout: float = 5.0,
) -> dict[str, Any]:
    _validate_serial_settings(settings)
    if not _is_positive_finite(ack_timeout):
        raise DeviceError("ACK timeout 必须是大于 0 的有限数值。")
    serial = _import_serial()
    request_id = new_request_id()
    command = format_pid_command(loop_name, params, request_id=request_id)
    ack_payload: dict[str, Any] | None = None
    try:
        with serial.serial_for_url(
            settings.port,
            baudrate=settings.baudrate,
            timeout=settings.timeout,
        ) as conn:
            conn.write((command + "\n").encode(settings.encoding))
            conn.flush()

            if await_ack:
                deadline = time.time() + ack_timeout
                while time.time() < deadline:
                    raw = conn.readline()
                    if not raw:
                        continue
                    line = raw.decode(settings.encoding, errors="replace").strip()
                    message = parse_line(line)
                    if (
                        message.msg_type == "NACK"
                        and message.request_id == request_id
                        and message.loop_name == loop_name
                    ):
                        raise DeviceError(
                            f"Device rejected PID update: {message.payload}",
                            details={"request_id": request_id, "loop": loop_name},
                        )
                    if (
                        message.msg_type == "ACK"
                        and message.request_id == request_id
                        and message.loop_name == loop_name
                        and message.ack_params is not None
                    ):
                        actual = message.ack_params
                        tolerance = 1e-5
                        if any(
                            abs(received - expected) > tolerance
                            for received, expected in (
                                (actual.kp, params.kp),
                                (actual.ki, params.ki),
                                (actual.kd, params.kd),
                            )
                        ):
                            raise DeviceError(
                                "Acknowledged PID values do not match requested values.",
                                details={"request_id": request_id, "loop": loop_name},
                            )
                        ack_payload = message.ack_params.to_dict()
                        break
                if ack_payload is None:
                    raise DeviceError(
                        "Timed out waiting for a matching PID acknowledgment.",
                        hint="Do not assume the parameters were applied; inspect the device and retry.",
                        details={"request_id": request_id, "loop": loop_name},
                    )
    except DeviceError:
        raise
    except Exception as exc:
        raise DeviceError(
            f"Failed to send PID to {settings.port}: {exc}",
            details={"port": settings.port, "loop": loop_name},
        ) from exc

    return {
        "command": command,
        "request_id": request_id,
        "await_ack": await_ack,
        "ack": ack_payload,
    }


def _import_serial():
    try:
        import serial
    except ImportError as exc:
        raise DeviceError(
            "Serial commands require the `pyserial` package.",
            hint="Install pyserial before using `pid_tuner_project_cli device ...` commands.",
        ) from exc
    return serial


def _validate_serial_settings(settings: SerialSettings) -> None:
    if not settings.port.strip():
        raise DeviceError("串口名称不能为空。", hint="Windows 示例：--port COM3")
    if settings.baudrate <= 0:
        raise DeviceError("串口 baudrate 必须大于 0。")
    if not _is_positive_finite(settings.timeout):
        raise DeviceError("串口 timeout 必须是大于 0 的有限数值。")


def _is_positive_finite(value: float) -> bool:
    return value == value and value not in (float("inf"), float("-inf")) and value > 0.0


def _ready_loop(line: str) -> str | None:
    parts = line.split(":", 3)
    if len(parts) >= 3 and parts[0].upper() == "INFO" and parts[1].upper() == "READY":
        return parts[2]
    return None
