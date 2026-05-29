"""Workspace and profile services."""

from __future__ import annotations

from pid_tuner_project_cli.core.models import (
    PIDParams,
    ParamLimits,
    Profile,
    TargetMetrics,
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
        dependencies: dict[str, bool] = {}
        for name in ("serial", "openai"):
            try:
                __import__(name)
                dependencies[name] = True
            except ImportError:
                dependencies[name] = False
        payload = self.store.status() if self.store.exists() else {"root": str(self.store.root)}
        payload["dependencies"] = dependencies
        payload["initialized"] = self.store.exists()
        return payload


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
    ) -> Profile:
        existing = {profile.id for profile in self.store.list_profiles()}
        if profile_id in existing:
            raise ValidationError(f"Profile '{profile_id}' already exists.")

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
        )
        self.store.save_profile(profile)
        return profile
