from __future__ import annotations

from pathlib import Path
import unittest

from pid_tuner_project_cli.core.protocol import format_pid_command, parse_line


class ProtocolTests(unittest.TestCase):
    def test_protocol_v2_fixture_contains_correlated_ack_and_nack(self) -> None:
        fixture = (
            Path(__file__).parent
            / "fixtures"
            / "protocol_v2"
            / "ack_and_nack.txt"
        )
        messages = [
            parse_line(line)
            for line in fixture.read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(messages[0].request_id, "req001")
        self.assertEqual(messages[1].request_id, "req002")
        self.assertEqual(messages[1].error_code, "OUT_OF_RANGE")
        self.assertIsNone(messages[2].request_id)

    def test_parse_data_message(self) -> None:
        message = parse_line("DATA:speed:0.1000,100.0,95.0,5.0,88.0")
        self.assertEqual(message.msg_type, "DATA")
        self.assertEqual(message.loop_name, "speed")
        self.assertIsNotNone(message.data_sample)
        assert message.data_sample is not None
        self.assertAlmostEqual(message.data_sample.actual, 95.0)

    def test_parse_ack_message(self) -> None:
        message = parse_line("ACK:req123:speed:1.000000,0.100000,0.050000")
        self.assertEqual(message.msg_type, "ACK")
        self.assertEqual(message.request_id, "req123")
        self.assertIsNotNone(message.ack_params)
        assert message.ack_params is not None
        self.assertAlmostEqual(message.ack_params.kp, 1.0)

    def test_format_pid_command(self) -> None:
        params = parse_line("ACK:req123:speed:1,0.1,0.05").ack_params
        assert params is not None
        command = format_pid_command("speed", params, request_id="req123")
        self.assertEqual(command, "PID:req123:speed:1.000000,0.100000,0.050000")

    def test_parse_nack_message(self) -> None:
        message = parse_line("NACK:req123:speed:OUT_OF_RANGE:kp")
        self.assertEqual(message.msg_type, "NACK")
        self.assertEqual(message.request_id, "req123")
        self.assertEqual(message.error_code, "OUT_OF_RANGE")

    def test_legacy_ack_is_not_correlated(self) -> None:
        message = parse_line("ACK:speed:1.0,0.1,0.05")
        self.assertEqual(message.msg_type, "ACK")
        self.assertIsNone(message.request_id)
