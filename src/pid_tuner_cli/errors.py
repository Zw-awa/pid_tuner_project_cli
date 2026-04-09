"""CLI error types with stable exit codes."""

from __future__ import annotations


class CLIError(Exception):
    """Base application error."""

    exit_code = 1
    kind = "error"

    def __init__(
        self,
        message: str,
        *,
        hint: str | None = None,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.details = details or {}

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "kind": self.kind,
            "message": self.message,
        }
        if self.hint:
            payload["hint"] = self.hint
        if self.details:
            payload["details"] = self.details
        return payload


class UsageError(CLIError):
    exit_code = 2
    kind = "usage_error"


class WorkspaceError(CLIError):
    exit_code = 3
    kind = "workspace_error"


class NotFoundError(CLIError):
    exit_code = 4
    kind = "not_found"


class ValidationError(CLIError):
    exit_code = 5
    kind = "validation_error"


class DeviceError(CLIError):
    exit_code = 6
    kind = "device_error"


class TuningError(CLIError):
    exit_code = 7
    kind = "tuning_error"


class ConfigError(CLIError):
    exit_code = 8
    kind = "config_error"
