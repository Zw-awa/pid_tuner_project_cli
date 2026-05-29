"""Serial device helpers for probing, capture, monitor, and parameter send."""

from __future__ import annotations

import time
from typing import Any

from pid_tuner_project_cli.core.models import DataSample, PIDParams, SerialSettings
from pid_tuner_project_cli.core.protocol import format_pid_command, parse_line
from pid_tuner_project_cli.errors import DeviceError


def probe(settings: SerialSettings) -> dict[str, Any]:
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
                    }
                )
    except Exception as exc:
        raise DeviceError(
            f"Serial monitor failed on {settings.port}: {exc}",
            details={"port": settings.port},
        ) from exc
    return items


def send_pid(
    settings: SerialSettings,
    *,
    loop_name: str,
    params: PIDParams,
    await_ack: bool = False,
    ack_timeout: float = 5.0,
) -> dict[str, Any]:
    serial = _import_serial()
    command = format_pid_command(loop_name, params)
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
                    if message.msg_type == "ACK" and message.ack_params is not None:
                        ack_payload = message.ack_params.to_dict()
                        break
    except Exception as exc:
        raise DeviceError(
            f"Failed to send PID to {settings.port}: {exc}",
            details={"port": settings.port, "loop": loop_name},
        ) from exc

    return {
        "command": command,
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
