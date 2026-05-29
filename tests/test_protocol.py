from __future__ import annotations

import unittest

from pid_tuner_project_cli.core.protocol import format_pid_command, parse_line


class ProtocolTests(unittest.TestCase):
    def test_parse_data_message(self) -> None:
        message = parse_line("DATA:speed:0.1000,100.0,95.0,5.0,88.0")
        self.assertEqual(message.msg_type, "DATA")
        self.assertEqual(message.loop_name, "speed")
        self.assertIsNotNone(message.data_sample)
        assert message.data_sample is not None
        self.assertAlmostEqual(message.data_sample.actual, 95.0)

    def test_parse_ack_message(self) -> None:
        message = parse_line("ACK:speed:1.000000,0.100000,0.050000")
        self.assertEqual(message.msg_type, "ACK")
        self.assertIsNotNone(message.ack_params)
        assert message.ack_params is not None
        self.assertAlmostEqual(message.ack_params.kp, 1.0)

    def test_format_pid_command(self) -> None:
        command = format_pid_command("speed", parse_line("ACK:speed:1,0.1,0.05").ack_params)
        self.assertEqual(command, "PID:speed:1.000000,0.100000,0.050000")
