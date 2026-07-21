"""Report and export workflows."""

from __future__ import annotations

from pathlib import Path

from pid_tuner_project_cli.core.analysis import analyze, metrics_lines
from pid_tuner_project_cli.core.workspace import WorkspaceStore


class ReportService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def trace_report(self, trace_ids: list[str]) -> dict[str, object]:
        items = []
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
        return {"items": items}

    def session_report(self, session_id: str) -> dict[str, object]:
        session = self.store.get_session(session_id)
        proposals = [self.store.get_proposal(item).to_dict() for item in session.proposal_ids]
        traces = [self.store.get_trace(item).to_dict() for item in session.trace_ids]
        return {
            "session": session.to_dict(),
            "trace_count": len(traces),
            "proposal_count": len(proposals),
            "traces": traces,
            "proposals": proposals,
        }

    def export_c(
        self,
        *,
        profile_id: str,
        format_name: str = "define",
        output_path: str | None = None,
    ) -> dict[str, object]:
        profile = self.store.get_profile(profile_id)
        prefix = profile.id.upper()
        if format_name == "struct":
            code = (
                "typedef struct {\n"
                "    float kp;\n"
                "    float ki;\n"
                "    float kd;\n"
                "} PID_Params_t;\n\n"
                f"const PID_Params_t {prefix}_PID = {{\n"
                f"    .kp = {profile.pid.kp:.6f}f,\n"
                f"    .ki = {profile.pid.ki:.6f}f,\n"
                f"    .kd = {profile.pid.kd:.6f}f,\n"
                "};\n"
            )
        else:
            code = (
                f"#define {prefix}_KP {profile.pid.kp:.6f}f\n"
                f"#define {prefix}_KI {profile.pid.ki:.6f}f\n"
                f"#define {prefix}_KD {profile.pid.kd:.6f}f\n"
            )
        saved_to = None
        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(code, encoding="utf-8")
            saved_to = str(path)
        return {
            "profile_id": profile.id,
            "format": format_name,
            "code": code,
            "saved_to": saved_to,
        }
