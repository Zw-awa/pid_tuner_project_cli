from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


class CLISubprocessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_root = ROOT / ".tmp_test_runs"
        self.temp_root.mkdir(exist_ok=True)
        self.test_dir = self.temp_root / f"case_{uuid4().hex[:8]}"
        self.workspace = self.test_dir / "workspace"
        self.test_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def run_cli(self, *args: str, expect_code: int = 0) -> dict[str, object]:
        env = os.environ.copy()
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(SRC) if not existing else str(SRC) + os.pathsep + existing
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pid_tuner_project_cli",
                "--json",
                "--workspace",
                str(self.workspace),
                *args,
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            env=env,
        )
        if result.returncode != expect_code:
            raise AssertionError(
                f"CLI exited with {result.returncode}, expected {expect_code}.\n"
                f"stdout:\n{result.stdout}\n\nstderr:\n{result.stderr}"
            )
        return json.loads(result.stdout)

    def test_workspace_init_and_profile_list(self) -> None:
        init_payload = self.run_cli("workspace", "init")
        self.assertTrue(init_payload["ok"])
        self.assertEqual(len(init_payload["data"]["profiles"]), 4)

        list_payload = self.run_cli("profile", "list")
        self.assertEqual(len(list_payload["data"]), 4)

    def test_beginner_shortcuts_initialize_and_run_quickstart(self) -> None:
        payload = self.run_cli("quickstart")
        self.assertTrue(payload["data"]["workspace_created"])
        self.assertEqual(payload["data"]["profile"], "speed")
        self.assertTrue(payload["data"]["trace"]["id"].startswith("trace_"))
        self.assertTrue(payload["data"]["proposal"]["id"].startswith("proposal_"))

        doctor = self.run_cli("doctor")
        self.assertEqual(doctor["data"]["overall"], "ready")
        checks = {item["id"]: item for item in doctor["data"]["checks"]}
        self.assertEqual(checks["workspace"]["status"], "ok")

    def test_serial_config_is_saved_without_editing_json(self) -> None:
        self.run_cli("init")
        payload = self.run_cli(
            "config",
            "serial",
            "--port",
            "COM9",
            "--baudrate",
            "230400",
            "--timeout",
            "0.5",
        )
        self.assertEqual(payload["data"]["port"], "COM9")
        self.assertEqual(payload["data"]["baudrate"], 230400)

        shown = self.run_cli("config", "show")
        self.assertEqual(shown["data"]["serial"]["port"], "COM9")

    def test_simulate_analyze_and_propose(self) -> None:
        self.run_cli("workspace", "init")
        trace_payload = self.run_cli("trace", "simulate", "--profile", "speed")
        trace_id = trace_payload["data"][0]["id"]

        analyze_payload = self.run_cli("analyze", "trace", trace_id)
        self.assertEqual(analyze_payload["data"][0]["trace"]["id"], trace_id)

        proposal_payload = self.run_cli("tune", "propose", trace_id)
        proposal = proposal_payload["data"][0]["proposal"]
        self.assertEqual(proposal["trace_id"], trace_id)

    def test_dry_run_apply_and_device_send(self) -> None:
        self.run_cli("workspace", "init")
        trace_payload = self.run_cli("trace", "simulate", "--profile", "speed")
        trace_id = trace_payload["data"][0]["id"]
        proposal_payload = self.run_cli("tune", "propose", trace_id)
        proposal_id = proposal_payload["data"][0]["proposal"]["id"]

        apply_payload = self.run_cli("tune", "apply", proposal_id, "--dry-run")
        self.assertTrue(apply_payload["data"]["dry_run"])

        send_payload = self.run_cli("device", "send-pid", "--profile", "speed", "--dry-run")
        self.assertTrue(send_payload["data"]["dry_run"])

    def test_applied_proposal_cannot_be_replayed(self) -> None:
        self.run_cli("init")
        trace_payload = self.run_cli("trace", "simulate", "--profile", "speed")
        trace_id = trace_payload["data"][0]["id"]
        proposal_payload = self.run_cli("tune", "propose", trace_id)
        proposal_id = proposal_payload["data"][0]["proposal"]["id"]

        self.run_cli("tune", "apply", proposal_id)
        replay = self.run_cli("tune", "apply", proposal_id, expect_code=7)
        self.assertEqual(replay["error"]["kind"], "tuning_error")
        self.assertIn("已经应用", replay["error"]["message"])

    def test_session_iterate_and_export(self) -> None:
        self.run_cli("workspace", "init")
        session_payload = self.run_cli(
            "session",
            "start",
            "--profile",
            "speed",
            "--source",
            "simulate",
        )
        session_id = session_payload["data"]["id"]

        iterate_payload = self.run_cli(
            "session",
            "iterate",
            session_id,
            "--cycles",
            "2",
            "--apply",
        )
        self.assertEqual(len(iterate_payload["data"]["generated_proposals"]), 2)

        export_path = self.test_dir / "speed_pid.h"
        export_payload = self.run_cli(
            "report",
            "export-c",
            "--profile",
            "speed",
            "--output",
            str(export_path),
        )
        self.assertEqual(export_payload["data"]["saved_to"], str(export_path))
        self.assertTrue(export_path.exists())

    def test_optimize_run_and_show(self) -> None:
        self.run_cli("workspace", "init")
        run_payload = self.run_cli(
            "optimize",
            "run",
            "--profile",
            "speed",
            "--mode",
            "bayes_only",
            "--strategy",
            "standard_bo",
            "--iterations",
            "4",
            "--live-view",
            "none",
        )
        run_id = run_payload["data"]["run"]["id"]
        output_dir = Path(run_payload["data"]["output_dir"])

        self.assertEqual(run_payload["data"]["run"]["status"], "completed")
        self.assertTrue((output_dir / "dashboard.json").exists())
        self.assertTrue((output_dir / "report.html").exists())
        self.assertTrue((output_dir / "summary.json").exists())
        self.assertTrue((output_dir / "trials.json").exists())

        list_payload = self.run_cli("optimize", "list")
        self.assertEqual(len(list_payload["data"]), 1)
        show_payload = self.run_cli("optimize", "show", run_id)
        self.assertEqual(show_payload["data"]["run"]["id"], run_id)
        self.assertEqual(show_payload["data"]["trial_count"], 4)

    def test_optimize_device_source_not_yet_supported(self) -> None:
        self.run_cli("workspace", "init")
        payload = self.run_cli(
            "optimize",
            "run",
            "--profile",
            "speed",
            "--source",
            "device",
            expect_code=5,
        )
        self.assertEqual(payload["error"]["kind"], "validation_error")

    def test_device_session_apply_requires_push_device(self) -> None:
        self.run_cli("workspace", "init")
        session_payload = self.run_cli(
            "session",
            "start",
            "--profile",
            "speed",
            "--source",
            "device",
            "--count",
            "10",
        )
        session_id = session_payload["data"]["id"]

        payload = self.run_cli(
            "session",
            "iterate",
            session_id,
            "--apply",
            expect_code=5,
        )
        self.assertEqual(payload["error"]["kind"], "validation_error")
        self.assertIn("--push-device", payload["error"]["message"])

    def test_device_capture_requires_a_finite_boundary(self) -> None:
        self.run_cli("init")
        payload = self.run_cli(
            "device",
            "capture",
            "--profile",
            "speed",
            expect_code=6,
        )
        self.assertEqual(payload["error"]["kind"], "device_error")
        self.assertIn("--duration", payload["error"]["message"])

    def test_device_verify_requires_enough_samples(self) -> None:
        self.run_cli("init")
        payload = self.run_cli(
            "device",
            "verify",
            "--profile",
            "speed",
            "--count",
            "5",
            expect_code=6,
        )
        self.assertEqual(payload["error"]["kind"], "device_error")
        self.assertIn("10", payload["error"]["message"])
