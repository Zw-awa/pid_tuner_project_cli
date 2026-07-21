from __future__ import annotations

from pathlib import Path
import unittest
from unittest import mock

from pid_tuner_project_cli.adapters.serial_device import (
    capture_samples,
    inspect_telemetry,
    send_pid,
)
from pid_tuner_project_cli.core.models import PIDParams, SerialSettings
from pid_tuner_project_cli.errors import DeviceError


class _Connection:
    def __init__(self, lines: list[bytes]) -> None:
        self.lines = list(lines)
        self.written = b""

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None

    def write(self, payload: bytes) -> None:
        self.written += payload

    def flush(self) -> None:
        return None

    def readline(self) -> bytes:
        return self.lines.pop(0) if self.lines else b""


class _SerialModule:
    def __init__(self, connection: _Connection) -> None:
        self.connection = connection

    def serial_for_url(self, *args, **kwargs) -> _Connection:
        return self.connection


class SerialDeviceTests(unittest.TestCase):
    def test_capture_requires_duration_or_count(self) -> None:
        with self.assertRaisesRegex(DeviceError, "--duration"):
            capture_samples(SerialSettings(port="loop://"))

    def test_inspect_telemetry_accepts_stm32_fixture(self) -> None:
        fixture = (
            Path(__file__).parent
            / "fixtures"
            / "protocol_v2"
            / "stm32_ready_and_data.txt"
        )
        lines = [
            (line + "\n").encode("utf-8")
            for line in fixture.read_text(encoding="utf-8").splitlines()
        ]
        connection = _Connection(lines)
        with mock.patch(
            "pid_tuner_project_cli.adapters.serial_device._import_serial",
            return_value=_SerialModule(connection),
        ):
            inspection, samples = inspect_telemetry(
                SerialSettings(port="loop://", timeout=0.001),
                loop_name="speed",
                seconds=0.1,
                sample_count=12,
            )
        self.assertTrue(inspection["ready_seen"])
        self.assertEqual(inspection["valid_samples"], 12)
        self.assertEqual(len(samples), 12)
        self.assertAlmostEqual(inspection["sample_rate_hz"], 10.0)

    def test_inspect_telemetry_ignores_noise_and_other_loops(self) -> None:
        fixture_root = Path(__file__).parent / "fixtures" / "protocol_v2"
        source_lines = []
        for name in ("mixed_serial_noise.txt", "stm32_ready_and_data.txt"):
            source_lines.extend(
                (line + "\n").encode("utf-8")
                for line in (fixture_root / name).read_text(encoding="utf-8").splitlines()
            )
        connection = _Connection(source_lines)
        with mock.patch(
            "pid_tuner_project_cli.adapters.serial_device._import_serial",
            return_value=_SerialModule(connection),
        ):
            inspection, samples = inspect_telemetry(
                SerialSettings(port="loop://", timeout=0.001),
                loop_name="speed",
                seconds=0.1,
                sample_count=12,
            )
        self.assertEqual(len(samples), 12)
        self.assertEqual(inspection["invalid_data"], 1)
        self.assertEqual(inspection["other_loop_lines"], 2)

    def _send(self, line: bytes, *, timeout: float = 0.01):
        connection = _Connection([line])
        with (
            mock.patch(
                "pid_tuner_project_cli.adapters.serial_device._import_serial",
                return_value=_SerialModule(connection),
            ),
            mock.patch(
                "pid_tuner_project_cli.adapters.serial_device.new_request_id",
                return_value="req123",
            ),
        ):
            result = send_pid(
                SerialSettings(port="loop://", timeout=0.001),
                loop_name="speed",
                params=PIDParams(1.0, 0.1, 0.05),
                ack_timeout=timeout,
            )
        return connection, result

    def test_matching_ack_confirms_update(self) -> None:
        connection, result = self._send(
            b"ACK:req123:speed:1.000000,0.100000,0.050000\n"
        )
        self.assertEqual(
            connection.written,
            b"PID:req123:speed:1.000000,0.100000,0.050000\n",
        )
        self.assertEqual(result["ack"], {"kp": 1.0, "ki": 0.1, "kd": 0.05})

    def test_legacy_ack_cannot_confirm_v2_update(self) -> None:
        with self.assertRaisesRegex(DeviceError, "Timed out"):
            self._send(b"ACK:speed:1.000000,0.100000,0.050000\n")

    def test_nack_rejects_update(self) -> None:
        with self.assertRaisesRegex(DeviceError, "rejected"):
            self._send(b"NACK:req123:speed:OUT_OF_RANGE\n")

    def test_mismatched_parameters_reject_update(self) -> None:
        with self.assertRaisesRegex(DeviceError, "do not match"):
            self._send(b"ACK:req123:speed:2.000000,0.100000,0.050000\n")


if __name__ == "__main__":
    unittest.main()
