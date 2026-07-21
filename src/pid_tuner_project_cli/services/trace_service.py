"""Trace import, simulation, and analysis workflows."""

from __future__ import annotations

from pathlib import Path

from pid_tuner_project_cli.core.analysis import analyze, metrics_lines, parse_csv_data
from pid_tuner_project_cli.core.models import TraceRecord, make_id
from pid_tuner_project_cli.core.simulation import simulate_pid_response
from pid_tuner_project_cli.core.workspace import WorkspaceStore
from pid_tuner_project_cli.errors import ValidationError


class TraceService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def import_files(
        self,
        *,
        profile_id: str,
        files: list[str],
        notes: str = "",
    ) -> list[TraceRecord]:
        self.store.get_profile(profile_id)
        records: list[TraceRecord] = []
        for file_path in files:
            samples = parse_csv_data(file_path)
            trace_id = make_id("trace")
            note = notes or f"Imported from {Path(file_path).name}"
            records.append(
                self.store.save_trace(
                    profile_id=profile_id,
                    source="import",
                    samples=samples,
                    notes=note,
                    trace_id=trace_id,
                )
            )
        return records

    def simulate(
        self,
        *,
        profile_id: str,
        count: int = 1,
        target: float = 100.0,
        duration: float = 2.0,
        dt: float = 0.01,
        noise_std: float = 0.5,
        seed: int = 42,
    ) -> list[TraceRecord]:
        profile = self.store.get_profile(profile_id)
        if count <= 0:
            raise ValidationError("count 必须大于 0。")
        traces: list[TraceRecord] = []
        for offset in range(count):
            samples = simulate_pid_response(
                profile.pid,
                target=target,
                duration=duration,
                dt=dt,
                noise_std=noise_std,
                seed=seed + offset,
                output_limits=profile.output_limits,
            )
            traces.append(
                self.store.save_trace(
                    profile_id=profile_id,
                    source="simulate",
                    samples=samples,
                    notes=f"Simulated response for profile {profile_id}",
                    trace_id=make_id("trace"),
                )
            )
        return traces

    def list_traces(self) -> list[TraceRecord]:
        return self.store.list_traces()

    def show_trace(self, trace_id: str) -> dict[str, object]:
        trace = self.store.get_trace(trace_id)
        samples = self.store.load_trace_samples(trace_id)
        profile = self.store.get_profile(trace.profile_id)
        metrics = analyze(samples, output_limits=profile.output_limits)
        return {
            "trace": trace.to_dict(),
            "metrics": metrics.to_dict(),
            "sample_preview": [sample.to_row() for sample in samples[:5]],
        }

    def analyze_traces(self, trace_ids: list[str]) -> list[dict[str, object]]:
        items: list[dict[str, object]] = []
        for trace_id in trace_ids:
            trace = self.store.get_trace(trace_id)
            profile = self.store.get_profile(trace.profile_id)
            metrics = analyze(
                self.store.load_trace_samples(trace_id),
                output_limits=profile.output_limits,
            )
            items.append(
                {
                    "trace": trace.to_dict(),
                    "metrics": metrics.to_dict(),
                    "summary_lines": metrics_lines(metrics),
                }
            )
        return items

    def analyze_files(self, files: list[str]) -> list[dict[str, object]]:
        items: list[dict[str, object]] = []
        for file_path in files:
            metrics = analyze(parse_csv_data(file_path))
            items.append(
                {
                    "file": str(Path(file_path)),
                    "metrics": metrics.to_dict(),
                    "summary_lines": metrics_lines(metrics),
                }
            )
        return items
