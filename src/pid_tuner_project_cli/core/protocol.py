"""Serial message parsing and formatting."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
import secrets

from pid_tuner_project_cli.core.models import DataSample, PIDParams


@dataclass(frozen=True)
class ParsedMessage:
    msg_type: str
    loop_name: str
    payload: str
    data_sample: DataSample | None = None
    ack_params: PIDParams | None = None
    request_id: str | None = None
    error_code: str | None = None


_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")


def new_request_id() -> str:
    return secrets.token_hex(6)


def parse_line(line: str) -> ParsedMessage:
    line = line.strip()
    if not line:
        return ParsedMessage(msg_type="UNKNOWN", loop_name="", payload="")

    parts = line.split(":")
    if len(parts) < 2:
        return ParsedMessage(msg_type="INFO", loop_name="", payload=line)

    msg_type = parts[0].upper()
    if msg_type == "DATA" and len(parts) == 3:
        return _parse_data(parts[1], parts[2])
    if msg_type == "ACK" and len(parts) == 4:
        return _parse_ack(parts[2], parts[3], request_id=parts[1])
    if msg_type == "NACK" and len(parts) >= 4:
        return ParsedMessage(
            msg_type="NACK",
            loop_name=parts[2],
            payload=":".join(parts[3:]),
            request_id=parts[1],
            error_code=parts[3],
        )
    # Receive-only compatibility for old firmware.
    if msg_type == "ACK" and len(parts) == 3:
        return _parse_ack(parts[1], parts[2])
    if msg_type == "INFO":
        return ParsedMessage(msg_type="INFO", loop_name="", payload=":".join(parts[1:]))
    return ParsedMessage(msg_type="UNKNOWN", loop_name="", payload=line)


def format_pid_command(
    loop_name: str,
    params: PIDParams,
    *,
    request_id: str | None = None,
) -> str:
    request_id = request_id or new_request_id()
    _validate_token("request_id", request_id)
    _validate_token("loop_name", loop_name)
    if not all(math.isfinite(value) for value in (params.kp, params.ki, params.kd)):
        raise ValueError("PID parameters must be finite")
    return (
        f"PID:{request_id}:{loop_name}:"
        f"{params.kp:.6f},{params.ki:.6f},{params.kd:.6f}"
    )


def _parse_data(loop_name: str, payload: str) -> ParsedMessage:
    parts = payload.split(",")
    try:
        sample = DataSample.from_row(parts)
        return ParsedMessage(
            msg_type="DATA",
            loop_name=loop_name,
            payload=payload,
            data_sample=sample,
        )
    except ValueError:
        return ParsedMessage(msg_type="DATA", loop_name=loop_name, payload=payload)


def _parse_ack(
    loop_name: str,
    payload: str,
    *,
    request_id: str | None = None,
) -> ParsedMessage:
    parts = payload.split(",")
    try:
        if len(parts) < 3:
            raise ValueError("ACK payload requires three fields")
        params = PIDParams(
            kp=float(parts[0].strip()),
            ki=float(parts[1].strip()),
            kd=float(parts[2].strip()),
        )
        if not all(math.isfinite(value) for value in (params.kp, params.ki, params.kd)):
            raise ValueError("ACK parameters must be finite")
        return ParsedMessage(
            msg_type="ACK",
            loop_name=loop_name,
            payload=payload,
            ack_params=params,
            request_id=request_id,
        )
    except ValueError:
        return ParsedMessage(
            msg_type="ACK",
            loop_name=loop_name,
            payload=payload,
            request_id=request_id,
        )


def _validate_token(name: str, value: str) -> None:
    if not _TOKEN_RE.fullmatch(value):
        raise ValueError(f"{name} contains unsupported characters")
