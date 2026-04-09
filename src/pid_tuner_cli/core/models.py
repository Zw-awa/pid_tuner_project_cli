"""Domain models for the PID tuning workspace."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_id(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"{prefix}_{stamp}_{uuid4().hex[:8]}"


@dataclass(frozen=True)
class PIDParams:
    kp: float
    ki: float
    kd: float

    def to_dict(self) -> dict[str, float]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "PIDParams":
        return cls(
            kp=float(raw.get("kp", 0.0)),
            ki=float(raw.get("ki", 0.0)),
            kd=float(raw.get("kd", 0.0)),
        )


@dataclass(frozen=True)
class ParamLimits:
    kp_min: float
    kp_max: float
    ki_min: float
    ki_max: float
    kd_min: float
    kd_max: float

    def clamp(self, params: PIDParams) -> PIDParams:
        return PIDParams(
            kp=max(self.kp_min, min(self.kp_max, params.kp)),
            ki=max(self.ki_min, min(self.ki_max, params.ki)),
            kd=max(self.kd_min, min(self.kd_max, params.kd)),
        )

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ParamLimits":
        return cls(
            kp_min=float(raw["kp_min"]),
            kp_max=float(raw["kp_max"]),
            ki_min=float(raw["ki_min"]),
            ki_max=float(raw["ki_max"]),
            kd_min=float(raw["kd_min"]),
            kd_max=float(raw["kd_max"]),
        )


@dataclass(frozen=True)
class TargetMetrics:
    max_overshoot_pct: float
    max_settling_time_s: float
    max_sse_pct: float

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TargetMetrics":
        return cls(
            max_overshoot_pct=float(raw["max_overshoot_pct"]),
            max_settling_time_s=float(raw["max_settling_time_s"]),
            max_sse_pct=float(raw["max_sse_pct"]),
        )


@dataclass(frozen=True)
class SerialSettings:
    port: str = "COM3"
    baudrate: int = 115200
    timeout: float = 1.0
    encoding: str = "utf-8"

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SerialSettings":
        return cls(
            port=str(raw.get("port", "COM3")),
            baudrate=int(raw.get("baudrate", 115200)),
            timeout=float(raw.get("timeout", 1.0)),
            encoding=str(raw.get("encoding", "utf-8")),
        )


@dataclass(frozen=True)
class LLMSettings:
    api_key_env: str = "DEEPSEEK_API_KEY"
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-reasoner"
    model_fallback: str = "deepseek-chat"
    temperature: float = 0.3
    max_tokens: int = 1024

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "LLMSettings":
        return cls(
            api_key_env=str(raw.get("api_key_env", "DEEPSEEK_API_KEY")),
            base_url=str(raw.get("base_url", "https://api.deepseek.com")),
            model=str(raw.get("model", "deepseek-reasoner")),
            model_fallback=str(raw.get("model_fallback", "deepseek-chat")),
            temperature=float(raw.get("temperature", 0.3)),
            max_tokens=int(raw.get("max_tokens", 1024)),
        )


@dataclass(frozen=True)
class TuningSettings:
    max_change_ratio: float = 0.2
    min_change_threshold: float = 0.01
    history_window: int = 10
    data_sample_count: int = 50
    convergence_patience: int = 3

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TuningSettings":
        return cls(
            max_change_ratio=float(raw.get("max_change_ratio", 0.2)),
            min_change_threshold=float(raw.get("min_change_threshold", 0.01)),
            history_window=int(raw.get("history_window", 10)),
            data_sample_count=int(raw.get("data_sample_count", 50)),
            convergence_patience=int(raw.get("convergence_patience", 3)),
        )


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    description: str
    pid: PIDParams
    limits: ParamLimits
    targets: TargetMetrics
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        raw = asdict(self)
        raw["pid"] = self.pid.to_dict()
        raw["limits"] = asdict(self.limits)
        raw["targets"] = asdict(self.targets)
        return raw

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Profile":
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            description=str(raw.get("description", "")),
            pid=PIDParams.from_dict(raw["pid"]),
            limits=ParamLimits.from_dict(raw["limits"]),
            targets=TargetMetrics.from_dict(raw["targets"]),
            created_at=str(raw.get("created_at", utc_now())),
            updated_at=str(raw.get("updated_at", utc_now())),
        )


@dataclass(frozen=True)
class DataSample:
    timestamp: float
    target: float
    actual: float
    error: float
    output: float

    def to_row(self) -> list[str]:
        return [
            f"{self.timestamp:.6f}",
            f"{self.target:.6f}",
            f"{self.actual:.6f}",
            f"{self.error:.6f}",
            f"{self.output:.6f}",
        ]

    @classmethod
    def from_row(cls, row: list[str]) -> "DataSample":
        if len(row) < 3:
            raise ValueError("row must contain at least timestamp,target,actual")
        timestamp = float(row[0].strip())
        target = float(row[1].strip())
        actual = float(row[2].strip())
        if len(row) >= 5:
            error = float(row[3].strip())
            output = float(row[4].strip())
        else:
            error = target - actual
            output = 0.0
        return cls(
            timestamp=timestamp,
            target=target,
            actual=actual,
            error=error,
            output=output,
        )


@dataclass(frozen=True)
class PerformanceMetrics:
    overshoot_pct: float
    settling_time_s: float
    steady_state_error_pct: float
    rise_time_s: float
    oscillation_count: int
    peak_error: float
    mean_abs_error: float
    rms_error: float
    is_diverging: bool
    is_saturated: bool
    data_points: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "PerformanceMetrics":
        return cls(
            overshoot_pct=float(raw["overshoot_pct"]),
            settling_time_s=float(raw["settling_time_s"]),
            steady_state_error_pct=float(raw["steady_state_error_pct"]),
            rise_time_s=float(raw["rise_time_s"]),
            oscillation_count=int(raw["oscillation_count"]),
            peak_error=float(raw["peak_error"]),
            mean_abs_error=float(raw["mean_abs_error"]),
            rms_error=float(raw["rms_error"]),
            is_diverging=bool(raw["is_diverging"]),
            is_saturated=bool(raw["is_saturated"]),
            data_points=int(raw["data_points"]),
        )

    def meets_targets(self, targets: TargetMetrics) -> bool:
        return (
            self.overshoot_pct <= targets.max_overshoot_pct
            and self.settling_time_s <= targets.max_settling_time_s
            and self.steady_state_error_pct <= targets.max_sse_pct
            and not self.is_diverging
        )


@dataclass(frozen=True)
class TraceRecord:
    id: str
    profile_id: str
    source: str
    csv_path: str
    created_at: str
    sample_count: int
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TraceRecord":
        return cls(
            id=str(raw["id"]),
            profile_id=str(raw["profile_id"]),
            source=str(raw["source"]),
            csv_path=str(raw["csv_path"]),
            created_at=str(raw["created_at"]),
            sample_count=int(raw["sample_count"]),
            notes=str(raw.get("notes", "")),
        )


@dataclass(frozen=True)
class TuningProposal:
    id: str
    profile_id: str
    trace_id: str
    backend: str
    created_at: str
    current_pid: PIDParams
    proposed_pid: PIDParams
    metrics: PerformanceMetrics
    reason: str
    confidence: float
    expected_improvement: str
    converged: bool
    applied: bool = False

    def to_dict(self) -> dict[str, Any]:
        raw = asdict(self)
        raw["current_pid"] = self.current_pid.to_dict()
        raw["proposed_pid"] = self.proposed_pid.to_dict()
        raw["metrics"] = self.metrics.to_dict()
        return raw

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TuningProposal":
        return cls(
            id=str(raw["id"]),
            profile_id=str(raw["profile_id"]),
            trace_id=str(raw["trace_id"]),
            backend=str(raw["backend"]),
            created_at=str(raw["created_at"]),
            current_pid=PIDParams.from_dict(raw["current_pid"]),
            proposed_pid=PIDParams.from_dict(raw["proposed_pid"]),
            metrics=PerformanceMetrics.from_dict(raw["metrics"]),
            reason=str(raw.get("reason", "")),
            confidence=float(raw.get("confidence", 0.0)),
            expected_improvement=str(raw.get("expected_improvement", "")),
            converged=bool(raw.get("converged", False)),
            applied=bool(raw.get("applied", False)),
        )


@dataclass(frozen=True)
class SessionRecord:
    id: str
    profile_id: str
    source: str
    source_config: dict[str, Any]
    status: str
    created_at: str
    updated_at: str
    iteration_count: int
    current_pid: PIDParams
    trace_ids: list[str]
    proposal_ids: list[str]
    last_metrics: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        raw = asdict(self)
        raw["current_pid"] = self.current_pid.to_dict()
        return raw

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SessionRecord":
        return cls(
            id=str(raw["id"]),
            profile_id=str(raw["profile_id"]),
            source=str(raw["source"]),
            source_config=dict(raw.get("source_config", {})),
            status=str(raw["status"]),
            created_at=str(raw["created_at"]),
            updated_at=str(raw["updated_at"]),
            iteration_count=int(raw.get("iteration_count", 0)),
            current_pid=PIDParams.from_dict(raw["current_pid"]),
            trace_ids=list(raw.get("trace_ids", [])),
            proposal_ids=list(raw.get("proposal_ids", [])),
            last_metrics=dict(raw["last_metrics"]) if raw.get("last_metrics") else None,
        )


@dataclass(frozen=True)
class WorkspaceConfig:
    version: int = 1
    name: str = "PID Tuner Workspace"
    created_at: str = field(default_factory=utc_now)
    default_backend: str = "heuristic"
    serial: SerialSettings = field(default_factory=SerialSettings)
    llm: LLMSettings = field(default_factory=LLMSettings)
    tuning: TuningSettings = field(default_factory=TuningSettings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "name": self.name,
            "created_at": self.created_at,
            "default_backend": self.default_backend,
            "serial": asdict(self.serial),
            "llm": asdict(self.llm),
            "tuning": asdict(self.tuning),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "WorkspaceConfig":
        return cls(
            version=int(raw.get("version", 1)),
            name=str(raw.get("name", "PID Tuner Workspace")),
            created_at=str(raw.get("created_at", utc_now())),
            default_backend=str(raw.get("default_backend", "heuristic")),
            serial=SerialSettings.from_dict(raw.get("serial", {})),
            llm=LLMSettings.from_dict(raw.get("llm", {})),
            tuning=TuningSettings.from_dict(raw.get("tuning", {})),
        )
