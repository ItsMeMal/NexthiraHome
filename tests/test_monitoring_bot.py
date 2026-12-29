import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from nexthira_home import monitoring, monitoring_bot


class MonitoringBotTests(unittest.TestCase):
    def test_command_parser_accepts_bot_suffix_and_arguments(self):
        self.assertEqual(
            monitoring_bot.parse_command("/status@NexthiraBot"),
            ("/status", ""),
        )
        self.assertEqual(
            monitoring_bot.parse_command("/subscribe"),
            ("/subscribe", ""),
        )
        self.assertEqual(
            monitoring_bot.parse_command("/set-threshold cpu 80"),
            None,
        )
        self.assertIsNone(monitoring_bot.parse_command("hello there"))

    def test_help_includes_read_only_commands_and_subscription(self):
        message = monitoring_bot.help_message()
        for command in ("/status", "/battery", "/sensors", "/services", "/alerts", "/subscribe", "/unsubscribe"):
            self.assertIn(command, message)
        self.assertIn("read-only", message.lower())

    def test_status_formats_unavailable_temperature_explicitly(self):
        sample = {
            "cpu": 12.0, "memory": 35.2, "disk": 41.0,
            "temperature": None, "rx": 100, "tx": 200, "ts": time.time(),
        }
        with patch.object(monitoring_bot, "_metric_sample", return_value=sample), \
             patch.object(monitoring_bot, "_uptime_seconds", return_value=3600), \
             patch.object(monitoring_bot.socket, "gethostname", return_value="test-host"):
            response = monitoring_bot.build_response("/status")
        self.assertIn("test-host", response)
        self.assertIn("CPU: 12.0%", response)
        self.assertIn("Temperature: unavailable", response)

    def test_battery_command_reports_missing_termux_api(self):
        with patch.object(monitoring_bot.mobile_runtime, "is_termux", return_value=True), \
             patch.object(monitoring_bot.mobile_runtime, "read_battery_status", return_value={
                 "available": False, "message": "Termux:API not installed"
             }):
            response = monitoring_bot.build_response("/battery")
        self.assertIn("unavailable", response.lower())
        self.assertIn("Termux:API not installed", response)

    def test_sensor_command_only_requests_one_shot_sample(self):
        sample = {
            "available": True, "count": 1,
            "sensors": [{"name": "Accelerometer", "values": [1.0, 2.0, 3.0], "unit": "m/s²"}],
        }
        with patch.object(monitoring_bot.mobile_runtime, "is_termux", return_value=True), \
             patch.object(monitoring_bot.mobile_runtime, "read_device_sensor_sample", return_value=sample) as read:
            response = monitoring_bot.build_response("/sensors")
        read.assert_called_once_with()
        self.assertIn("Accelerometer", response)
        self.assertIn("one-shot", response)

    def test_services_report_android_restriction_instead_of_claiming_none(self):
        with patch.object(monitoring_bot.os_compat, "detect_environment", return_value={
            "capabilities": {"service_management": {
                "supported": False, "reason": "Termux does not expose Android host services."
            }}
        }):
            response = monitoring_bot.build_response("/services")
        self.assertIn("unavailable", response.lower())
        self.assertIn("Termux", response)

    def test_alert_notifications_are_deduplicated_and_send_recovery_once(self):
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(monitoring, "DB_FILE", Path(temporary) / "monitor.sqlite3"):
            db = monitoring.connect()
            alert_id = db.execute(
                "INSERT INTO alerts(ts,metric,value,threshold) VALUES(?,?,?,?)",
                (time.time(), "cpu", 95.0, 90.0),
            ).lastrowid
            db.commit()
            db.close()

            pending = monitoring_bot.pending_alert_deliveries("telegram:123")
            self.assertEqual(len(pending), 1)
            self.assertEqual(pending[0]["event_type"], "raised")
            raised_text = monitoring_bot.format_alert_notification(pending[0])
            self.assertIn("Monitoring alert", raised_text)

            monitoring_bot.mark_alert_delivered(alert_id, "telegram:123", "raised")
            self.assertEqual(monitoring_bot.pending_alert_deliveries("telegram:123"), [])

            db = monitoring.connect()
            db.execute("UPDATE alerts SET resolved_at=? WHERE id=?", (time.time(), alert_id))
            db.commit()
            db.close()

            recovered = monitoring_bot.pending_alert_deliveries("telegram:123")
            self.assertEqual(len(recovered), 1)
            self.assertEqual(recovered[0]["event_type"], "recovered")
            recovered_text = monitoring_bot.format_alert_notification(recovered[0])
            self.assertIn("Monitoring recovered", recovered_text)

            monitoring_bot.mark_alert_delivered(alert_id, "telegram:123", "recovered")
            self.assertEqual(monitoring_bot.pending_alert_deliveries("telegram:123"), [])


if __name__ == "__main__":
    unittest.main()
