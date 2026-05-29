"""Serial message parsing and formatting."""

from __future__ import annotations

from dataclasses import dataclass

from pid_tuner_project_cli.core.models import DataSample, PIDParams


@dataclass(frozen=True)
class ParsedMessage:
    msg_type: str
    loop_name: str
    payload: str
    data_sample: DataSample | None = None
    ack_params: PIDParams | None = None


def parse_line(line: str) -> ParsedMessage:
    line = line.strip()
    if not line:
        return ParsedMessage(msg_type="UNKNOWN", loop_name="", payload="")

    parts = line.split(":", 2)
    if len(parts) < 2:
        return ParsedMessage(msg_type="INFO", loop_name="", payload=line)

    msg_type = parts[0].upper()
    if msg_type == "DATA" and len(parts) == 3:
        return _parse_data(parts[1], parts[2])
    if msg_type == "ACK" and len(parts) == 3:
        return _parse_ack(parts[1], parts[2])
    if msg_type == "INFO":
        return ParsedMessage(msg_type="INFO", loop_name="", payload=":".join(parts[1:]))
    return ParsedMessage(msg_type="UNKNOWN", loop_name="", payload=line)


def format_pid_command(loop_name: str, params: PIDParams) -> str:
    return f"PID:{loop_name}:{params.kp:.6f},{params.ki:.6f},{params.kd:.6f}"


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


def _parse_ack(loop_name: str, payload: str) -> ParsedMessage:
    parts = payload.split(",")
    try:
        if len(parts) < 3:
            raise ValueError("ACK payload requires three fields")
        params = PIDParams(
            kp=float(parts[0].strip()),
            ki=float(parts[1].strip()),
            kd=float(parts[2].strip()),
        )
        return ParsedMessage(
            msg_type="ACK",
            loop_name=loop_name,
            payload=payload,
            ack_params=params,
        )
    except ValueError:
        return ParsedMessage(msg_type="ACK", loop_name=loop_name, payload=payload)
