from __future__ import annotations

from pathlib import Path
import unittest
from unittest import mock

from pid_tuner_project_cli.core.models import (
    PIDParams,
    ParamLimits,
    Profile,
    SerialSettings,
    TargetMetrics,
)
from pid_tuner_project_cli.core.protocol import parse_line
from pid_tuner_project_cli.errors import DeviceError
from pid_tuner_project_cli.services.device_service import DeviceService


FIXTURES = Path(__file__).parent / "fixtures" / "protocol_v2"


def _fixture_samples():
    samples = []
    for line in (FIXTURES / "stm32_ready_and_data.txt").read_text(encoding="utf-8").splitlines():
        message = parse_line(line)
        if message.data_sample is not None:
            samples.append(message.data_sample)
    return samples


class DeviceServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = Profile(
            id="speed",
            name="速度环",
            description="",
            pid=PIDParams(1.0, 0.1, 0.05),
            limits=ParamLimits(0.0, 10.0, 0.0, 5.0, 0.0, 2.0),
            targets=TargetMetrics(5.0, 1.0, 1.0),
            output_limits=(-100.0, 100.0),
        )
        self.store = mock.Mock()
        self.store.get_profile.return_value = self.profile
        self.service = DeviceService(self.store)
        self.settings = SerialSettings(port="loop://")
        self.inspection = {
            "port": "loop://",
            "baudrate": 115200,
            "loop": "speed",
            "ready_seen": True,
            "ready_line": "INFO:READY:speed:control=10ms,telemetry=100ms,demo=1",
            "valid_samples": 12,
            "invalid_data": 0,
            "other_loop_lines": 0,
            "unknown_lines": 0,
            "total_lines": 13,
            "first_timestamp": 0.1,
            "last_timestamp": 1.2,
            "sample_rate_hz": 10.0,
        }

    def test_read_only_verify_never_sends_pid(self) -> None:
        with (
            mock.patch(
                "pid_tuner_project_cli.services.device_service.inspect_telemetry",
                return_value=(self.inspection, _fixture_samples()),
            ),
            mock.patch(
                "pid_tuner_project_cli.services.device_service.send_pid_command"
            ) as send,
        ):
            result = self.service.verify(
                self.settings,
                profile_id="speed",
                seconds=5.0,
                sample_count=12,
                test_write=False,
            )
        send.assert_not_called()
        self.assertTrue(result["read_only"])
        self.assertFalse(result["protocol_v2_confirmed"])

    def test_write_verify_requires_matching_ack(self) -> None:
        with (
            mock.patch(
                "pid_tuner_project_cli.services.device_service.inspect_telemetry",
                return_value=(self.inspection, _fixture_samples()),
            ),
            mock.patch(
                "pid_tuner_project_cli.services.device_service.send_pid_command",
                return_value={
                    "request_id": "req001",
                    "ack": {"kp": 1.0, "ki": 0.1, "kd": 0.05},
                },
            ) as send,
        ):
            result = self.service.verify(
                self.settings,
                profile_id="speed",
                seconds=5.0,
                sample_count=12,
                test_write=True,
            )
        send.assert_called_once()
        self.assertTrue(result["protocol_v2_confirmed"])
        self.assertTrue(result["write_test"]["confirmed"])

    def test_bad_telemetry_is_reported_as_device_error(self) -> None:
        samples = _fixture_samples()
        samples[5] = type(samples[5])(
            timestamp=samples[5].timestamp,
            target=samples[5].target,
            actual=samples[5].actual,
            error=1.0,
            output=samples[5].output,
        )
        with mock.patch(
            "pid_tuner_project_cli.services.device_service.inspect_telemetry",
            return_value=(self.inspection, samples),
        ):
            with self.assertRaisesRegex(DeviceError, "质量检查"):
                self.service.verify(
                    self.settings,
                    profile_id="speed",
                    seconds=5.0,
                    sample_count=12,
                    test_write=False,
                )


if __name__ == "__main__":
    unittest.main()
