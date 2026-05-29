"""Product-first CLI for PID tuning workflows."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

from pid_tuner_project_cli.core.models import PIDParams, SerialSettings
from pid_tuner_project_cli.core.workspace import WorkspaceStore
from pid_tuner_project_cli.errors import CLIError, UsageError
from pid_tuner_project_cli.output import print_json, render_human
from pid_tuner_project_cli.services.device_service import DeviceService
from pid_tuner_project_cli.services.optimization_service import OptimizationService
from pid_tuner_project_cli.services.report_service import ReportService
from pid_tuner_project_cli.services.session_service import SessionService
from pid_tuner_project_cli.services.trace_service import TraceService
from pid_tuner_project_cli.services.tuning_service import TuningService
from pid_tuner_project_cli.services.workspace_service import ProfileService, WorkspaceService


class FriendlyArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise UsageError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = FriendlyArgumentParser(
        description="pid_tuner_project_cli - workspace, traces, tuning proposals, sessions, and device utilities",
    )
    parser.add_argument(
        "--workspace",
        default=str(Path.cwd() / ".pid_tuner_project_cli-workspace"),
        help="Workspace directory (default: ./.pid_tuner_project_cli-workspace)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output",
    )

    subparsers = parser.add_subparsers(dest="group", required=True)

    workspace = subparsers.add_parser("workspace", help="Manage workspace state")
    workspace_sub = workspace.add_subparsers(dest="action", required=True)
    workspace_sub.add_parser("init", help="Initialize the workspace").add_argument(
        "--force",
        action="store_true",
        help="Recreate workspace metadata and seed profiles",
    )
    workspace_sub.add_parser("status", help="Show workspace summary")
    workspace_sub.add_parser("doctor", help="Check workspace and optional dependencies")

    profile = subparsers.add_parser("profile", help="Manage tuning profiles")
    profile_sub = profile.add_subparsers(dest="action", required=True)
    profile_sub.add_parser("list", help="List profiles")
    profile_show = profile_sub.add_parser("show", help="Show a single profile")
    profile_show.add_argument("profile_id")
    profile_create = profile_sub.add_parser("create", help="Create a custom profile")
    profile_create.add_argument("profile_id")
    profile_create.add_argument("--name", required=True)
    profile_create.add_argument("--description", default="")
    profile_create.add_argument("--kp", type=float, required=True)
    profile_create.add_argument("--ki", type=float, required=True)
    profile_create.add_argument("--kd", type=float, required=True)
    profile_create.add_argument("--kp-min", type=float, required=True)
    profile_create.add_argument("--kp-max", type=float, required=True)
    profile_create.add_argument("--ki-min", type=float, required=True)
    profile_create.add_argument("--ki-max", type=float, required=True)
    profile_create.add_argument("--kd-min", type=float, required=True)
    profile_create.add_argument("--kd-max", type=float, required=True)
    profile_create.add_argument("--max-overshoot-pct", type=float, required=True)
    profile_create.add_argument("--max-settling-time-s", type=float, required=True)
    profile_create.add_argument("--max-sse-pct", type=float, required=True)

    trace = subparsers.add_parser("trace", help="Manage traces from import, simulation, and capture")
    trace_sub = trace.add_subparsers(dest="action", required=True)
    trace_import = trace_sub.add_parser("import", help="Import one or more CSV traces")
    trace_import.add_argument("--profile", required=True)
    trace_import.add_argument("files", nargs="+")
    trace_import.add_argument("--notes", default="")
    trace_sub.add_parser("list", help="List stored traces")
    trace_show = trace_sub.add_parser("show", help="Show a stored trace")
    trace_show.add_argument("trace_id")
    trace_simulate = trace_sub.add_parser("simulate", help="Generate simulated traces")
    trace_simulate.add_argument("--profile", required=True)
    trace_simulate.add_argument("--count", type=int, default=1)
    trace_simulate.add_argument("--target", type=float, default=100.0)
    trace_simulate.add_argument("--duration", type=float, default=2.0)
    trace_simulate.add_argument("--dt", type=float, default=0.01)
    trace_simulate.add_argument("--noise-std", type=float, default=0.5)
    trace_simulate.add_argument("--seed", type=int, default=42)

    analyze = subparsers.add_parser("analyze", help="Analyze traces or raw files")
    analyze_sub = analyze.add_subparsers(dest="action", required=True)
    analyze_trace = analyze_sub.add_parser("trace", help="Analyze one or more stored traces")
    analyze_trace.add_argument("trace_ids", nargs="+")
    analyze_file = analyze_sub.add_parser("file", help="Analyze one or more CSV files")
    analyze_file.add_argument("files", nargs="+")

    tune = subparsers.add_parser("tune", help="Create and apply tuning proposals")
    tune_sub = tune.add_subparsers(dest="action", required=True)
    tune_propose = tune_sub.add_parser("propose", help="Create proposal(s) from stored traces")
    tune_propose.add_argument("trace_ids", nargs="+")
    tune_propose.add_argument(
        "--backend",
        choices=("auto", "heuristic", "llm"),
        default="auto",
    )
    tune_show = tune_sub.add_parser("show", help="Show a stored proposal")
    tune_show.add_argument("proposal_id")
    tune_apply = tune_sub.add_parser("apply", help="Apply a proposal to a profile")
    tune_apply.add_argument("proposal_id")
    tune_apply.add_argument("--dry-run", action="store_true")

    optimize = subparsers.add_parser("optimize", help="Run Bayesian PID optimization workflows")
    optimize_sub = optimize.add_subparsers(dest="action", required=True)
    optimize_run = optimize_sub.add_parser("run", help="Run a new optimization job")
    optimize_run.add_argument("--profile", required=True)
    optimize_run.add_argument(
        "--mode",
        choices=("bayes_only", "bayes_llm"),
        default="bayes_only",
    )
    optimize_run.add_argument(
        "--strategy",
        choices=("standard_bo", "digit_hierarchical"),
        default="standard_bo",
    )
    optimize_run.add_argument(
        "--source",
        choices=("simulate", "device"),
        default="simulate",
    )
    optimize_run.add_argument("--iterations", type=int)
    optimize_run.add_argument("--target", type=float, default=100.0)
    optimize_run.add_argument("--duration", type=float, default=2.0)
    optimize_run.add_argument("--dt", type=float, default=0.01)
    optimize_run.add_argument("--noise-std", type=float, default=0.5)
    optimize_run.add_argument("--seed", type=int, default=42)
    optimize_run.add_argument(
        "--live-view",
        choices=("auto", "matplotlib", "none"),
        default="auto",
    )
    optimize_sub.add_parser("list", help="List optimization runs")
    optimize_show = optimize_sub.add_parser("show", help="Show a stored optimization run")
    optimize_show.add_argument("run_id")

    session = subparsers.add_parser("session", help="Manage iterative tuning sessions")
    session_sub = session.add_subparsers(dest="action", required=True)
    session_sub.add_parser("list", help="List sessions")
    session_status = session_sub.add_parser("status", help="Show session status")
    session_status.add_argument("session_id")
    session_start = session_sub.add_parser("start", help="Create a new session")
    session_start.add_argument("--profile", required=True)
    session_start.add_argument("--source", choices=("trace", "simulate", "device"), required=True)
    session_start.add_argument("--trace-id")
    session_start.add_argument("--target", type=float, default=100.0)
    session_start.add_argument("--duration", type=float, default=2.0)
    session_start.add_argument("--dt", type=float, default=0.01)
    session_start.add_argument("--noise-std", type=float, default=0.5)
    session_start.add_argument("--seed", type=int, default=42)
    session_start.add_argument("--port")
    session_start.add_argument("--baudrate", type=int)
    session_start.add_argument("--count", type=int)
    session_start.add_argument("--capture-duration", type=float)
    session_iterate = session_sub.add_parser("iterate", help="Run one or more session cycles")
    session_iterate.add_argument("session_id")
    session_iterate.add_argument("--cycles", type=int, default=1)
    session_iterate.add_argument(
        "--backend",
        choices=("auto", "heuristic", "llm"),
        default="auto",
    )
    session_iterate.add_argument("--apply", action="store_true")
    session_iterate.add_argument("--dry-run", action="store_true")
    session_iterate.add_argument("--push-device", action="store_true")

    device = subparsers.add_parser("device", help="Serial device utilities")
    device_sub = device.add_subparsers(dest="action", required=True)
    device_probe = device_sub.add_parser("probe", help="Probe a serial device")
    _add_serial_options(device_probe)
    device_monitor = device_sub.add_parser("monitor", help="Read device messages")
    _add_serial_options(device_monitor)
    device_monitor.add_argument("--seconds", type=float, default=5.0)
    device_monitor.add_argument("--max-messages", type=int, default=20)
    device_capture = device_sub.add_parser("capture", help="Capture trace samples from a device")
    _add_serial_options(device_capture)
    device_capture.add_argument("--profile", required=True)
    device_capture.add_argument("--duration", type=float)
    device_capture.add_argument("--count", type=int)
    device_capture.add_argument("--notes", default="")
    device_send = device_sub.add_parser("send-pid", help="Send PID values to a device")
    _add_serial_options(device_send)
    device_send.add_argument("--profile")
    device_send.add_argument("--loop")
    device_send.add_argument("--kp", type=float)
    device_send.add_argument("--ki", type=float)
    device_send.add_argument("--kd", type=float)
    device_send.add_argument("--await-ack", action="store_true")
    device_send.add_argument("--dry-run", action="store_true")

    report = subparsers.add_parser("report", help="Generate reports and exports")
    report_sub = report.add_subparsers(dest="action", required=True)
    report_trace = report_sub.add_parser("trace", help="Report on one or more traces")
    report_trace.add_argument("trace_ids", nargs="+")
    report_session = report_sub.add_parser("session", help="Report on a session")
    report_session.add_argument("session_id")
    report_export = report_sub.add_parser("export-c", help="Export PID params as C code")
    report_export.add_argument("--profile", required=True)
    report_export.add_argument("--format", choices=("define", "struct"), default="define")
    report_export.add_argument("--output")

    return parser


def main(argv: list[str] | None = None) -> int:
    actual_argv = sys.argv[1:] if argv is None else argv
    parser = build_parser()
    json_mode_hint = "--json" in actual_argv

    try:
        args = parser.parse_args(actual_argv)
        store = WorkspaceStore(args.workspace)
        command_key, payload = dispatch(args, store)
        if args.json:
            print_json({"ok": True, "command": command_key, "data": payload})
        else:
            render_human(command_key, payload)
        return 0
    except CLIError as exc:
        if json_mode_hint:
            print_json({"ok": False, "error": exc.to_dict()})
        else:
            print(f"ERROR [{exc.kind}]: {exc.message}")
            if exc.hint:
                print(f"hint: {exc.hint}")
        return exc.exit_code


def dispatch(args: argparse.Namespace, store: WorkspaceStore) -> tuple[str, Any]:
    workspace_service = WorkspaceService(store)
    profile_service = ProfileService(store)
    trace_service = TraceService(store)
    tuning_service = TuningService(store)
    session_service = SessionService(store)
    device_service = DeviceService(store)
    report_service = ReportService(store)
    optimization_service = OptimizationService(store)

    if args.group == "workspace":
        if args.action == "init":
            return "workspace.init", workspace_service.init(force=args.force)
        if args.action == "status":
            if store.exists():
                return "workspace.status", workspace_service.status()
            return "workspace.status", {"initialized": False, "root": str(store.root)}
        return "workspace.doctor", workspace_service.doctor()

    if args.group == "profile":
        if args.action == "list":
            return "profile.list", profile_service.list_profiles()
        if args.action == "show":
            return "profile.show", profile_service.show_profile(args.profile_id)
        return "profile.create", profile_service.create_profile(
            profile_id=args.profile_id,
            name=args.name,
            description=args.description,
            kp=args.kp,
            ki=args.ki,
            kd=args.kd,
            kp_min=args.kp_min,
            kp_max=args.kp_max,
            ki_min=args.ki_min,
            ki_max=args.ki_max,
            kd_min=args.kd_min,
            kd_max=args.kd_max,
            max_overshoot_pct=args.max_overshoot_pct,
            max_settling_time_s=args.max_settling_time_s,
            max_sse_pct=args.max_sse_pct,
        )

    if args.group == "trace":
        if args.action == "import":
            return "trace.import", trace_service.import_files(
                profile_id=args.profile,
                files=args.files,
                notes=args.notes,
            )
        if args.action == "list":
            return "trace.list", trace_service.list_traces()
        if args.action == "show":
            return "trace.show", trace_service.show_trace(args.trace_id)
        return "trace.simulate", trace_service.simulate(
            profile_id=args.profile,
            count=args.count,
            target=args.target,
            duration=args.duration,
            dt=args.dt,
            noise_std=args.noise_std,
            seed=args.seed,
        )

    if args.group == "analyze":
        if args.action == "trace":
            return "analyze.trace", trace_service.analyze_traces(args.trace_ids)
        return "analyze.file", trace_service.analyze_files(args.files)

    if args.group == "tune":
        if args.action == "propose":
            return "tune.propose", tuning_service.propose(
                trace_ids=args.trace_ids,
                backend=args.backend,
            )
        if args.action == "show":
            return "tune.show", tuning_service.show(args.proposal_id)
        return "tune.apply", tuning_service.apply(args.proposal_id, dry_run=args.dry_run)

    if args.group == "session":
        if args.action == "list":
            return "session.list", session_service.list_sessions()
        if args.action == "status":
            return "session.status", session_service.status(args.session_id)
        if args.action == "start":
            return "session.start", session_service.start(
                profile_id=args.profile,
                source=args.source,
                trace_id=args.trace_id,
                target=args.target,
                duration=args.duration,
                dt=args.dt,
                noise_std=args.noise_std,
                seed=args.seed,
                port=args.port,
                baudrate=args.baudrate,
                count=args.count,
                capture_duration=args.capture_duration,
            ).to_dict()
        return "session.iterate", session_service.iterate(
            args.session_id,
            cycles=args.cycles,
            backend=args.backend,
            apply=args.apply,
            dry_run=args.dry_run,
            push_device=args.push_device,
        )

    if args.group == "optimize":
        if args.action == "list":
            return "optimize.list", optimization_service.list_runs()
        if args.action == "show":
            return "optimize.show", optimization_service.show_run(args.run_id)
        return "optimize.run", optimization_service.run(
            profile_id=args.profile,
            mode=args.mode,
            strategy=args.strategy,
            source=args.source,
            iterations=args.iterations,
            target=args.target,
            duration=args.duration,
            dt=args.dt,
            noise_std=args.noise_std,
            seed=args.seed,
            live_view=args.live_view,
        )

    if args.group == "device":
        settings = _resolve_serial_settings(store, args)
        if args.action == "probe":
            return "device.probe", device_service.probe(settings)
        if args.action == "monitor":
            return "device.monitor", device_service.monitor(
                settings,
                seconds=args.seconds,
                max_messages=args.max_messages,
            )
        if args.action == "capture":
            return "device.capture", device_service.capture(
                settings,
                profile_id=args.profile,
                duration=args.duration,
                count=args.count,
                notes=args.notes,
            )
        profile_id, params = _resolve_device_pid(store, args)
        return "device.send-pid", device_service.send_pid(
            settings,
            profile_id=profile_id,
            params=params,
            await_ack=args.await_ack,
            dry_run=args.dry_run,
        )

    if args.group == "report":
        if args.action == "trace":
            return "report.trace", report_service.trace_report(args.trace_ids)
        if args.action == "session":
            return "report.session", report_service.session_report(args.session_id)
        return "report.export-c", report_service.export_c(
            profile_id=args.profile,
            format_name=args.format,
            output_path=args.output,
        )

    raise UsageError(f"Unhandled command group: {args.group}")


def _resolve_serial_settings(store: WorkspaceStore, args: argparse.Namespace) -> SerialSettings:
    base = SerialSettings()
    if store.exists():
        try:
            base = store.load_config().serial
        except CLIError:
            base = SerialSettings()
    return SerialSettings(
        port=args.port or base.port,
        baudrate=args.baudrate or base.baudrate,
        timeout=getattr(args, "timeout", None) or base.timeout,
        encoding=getattr(args, "encoding", None) or base.encoding,
    )


def _resolve_device_pid(
    store: WorkspaceStore,
    args: argparse.Namespace,
) -> tuple[str, PIDParams]:
    if args.profile:
        profile = store.get_profile(args.profile)
        return profile.id, profile.pid
    if args.loop and args.kp is not None and args.ki is not None and args.kd is not None:
        return args.loop, PIDParams(kp=args.kp, ki=args.ki, kd=args.kd)
    raise UsageError(
        "device send-pid requires either --profile <id> or --loop plus --kp --ki --kd"
    )


def _add_serial_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--port")
    parser.add_argument("--baudrate", type=int)
    parser.add_argument("--timeout", type=float)
    parser.add_argument("--encoding")


if __name__ == "__main__":
    raise SystemExit(main())
