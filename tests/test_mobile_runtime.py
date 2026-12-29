import json
import os
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from nexthira_home import mobile_runtime


class MobileRuntimeTests(unittest.TestCase):
    def test_private_lan_detection_ignores_cellular_and_loopback_interfaces(self):
        from collections import namedtuple
        Address = namedtuple("Address", "family address")
        with patch.object(mobile_runtime.psutil, "net_if_addrs", return_value={
            "lo": [Address(mobile_runtime.socket.AF_INET, "127.0.0.1")],
            "rmnet_data0": [Address(mobile_runtime.socket.AF_INET, "10.20.30.4")],
            "wlan0": [Address(mobile_runtime.socket.AF_INET, "192.168.1.77")],
            "eth0": [Address(mobile_runtime.socket.AF_INET, "192.168.1.90")],
        }):
            self.assertEqual(mobile_runtime.get_private_lan_ipv4(), "192.168.1.77")

    def test_private_lan_detection_returns_none_without_wifi_or_ethernet(self):
        from collections import namedtuple
        Address = namedtuple("Address", "family address")
        with patch.object(mobile_runtime.psutil, "net_if_addrs", return_value={
            "rmnet_data0": [Address(mobile_runtime.socket.AF_INET, "10.20.30.4")],
        }):
            self.assertIsNone(mobile_runtime.get_private_lan_ipv4())

    def test_bind_host_defaults_to_localhost_and_uses_wifi_only_when_enabled(self):
        with tempfile.TemporaryDirectory() as temporary:
            settings = Path(temporary) / "mobile-settings.json"
            with patch.object(mobile_runtime, "SETTINGS_FILE", settings), \
                 patch.object(mobile_runtime, "is_termux", return_value=True), \
                 patch.object(mobile_runtime, "get_private_lan_ipv4", return_value="192.168.1.77"):
                self.assertEqual(mobile_runtime.resolve_bind_host(), "127.0.0.1")
                mobile_runtime.configure_network_mode("lan")
                self.assertEqual(mobile_runtime.resolve_bind_host(), "192.168.1.77")
                mobile_runtime.configure_network_mode("local")
                self.assertEqual(mobile_runtime.resolve_bind_host(), "127.0.0.1")

    def test_lan_mode_requires_a_private_wifi_or_ethernet_address(self):
        with patch.object(mobile_runtime, "is_termux", return_value=True), \
             patch.object(mobile_runtime, "get_private_lan_ipv4", return_value=None):
            with self.assertRaisesRegex(ValueError, "Hubungkan HP"):
                mobile_runtime.configure_network_mode("lan")

    def test_battery_status_converts_current_microamps_to_milliamps(self):
        payload = {
            "present": True, "percentage": 82, "temperature": 31.7,
            "voltage": 4012, "current": -825000, "health": "GOOD",
            "status": "DISCHARGING", "plugged": "UNPLUGGED", "cycle": 145,
        }
        with patch.object(mobile_runtime.shutil, "which", return_value="/termux/bin/termux-battery-status"), \
             patch.object(mobile_runtime.subprocess, "run", return_value=CompletedProcess([], 0, json.dumps(payload), "")):
            result = mobile_runtime.read_battery_status()
        self.assertTrue(result["available"])
        self.assertEqual(result["percentage"], 82)
        self.assertEqual(result["temperature_c"], 31.7)
        self.assertEqual(result["voltage_mv"], 4012)
        self.assertEqual(result["current_ma"], -825.0)
        self.assertEqual(result["cycle_count"], 145)

    def test_battery_temperature_accepts_comma_decimal_strings(self):
        self.assertEqual(mobile_runtime._number("27,4"), 27.4)
        self.assertIsNone(mobile_runtime._number("27,4,1"))

    def test_battery_sensor_reports_missing_termux_api_without_fake_values(self):
        with patch.object(mobile_runtime.shutil, "which", return_value=None):
            result = mobile_runtime.read_battery_status()
        self.assertFalse(result["available"])
        self.assertIsNone(result.get("percentage"))

    def test_boot_script_is_created_with_optional_wake_lock_and_can_be_removed(self):
        with tempfile.TemporaryDirectory() as temporary:
            boot_script = Path(temporary) / ".termux" / "boot" / "nexthira-home"
            with patch.object(mobile_runtime, "BOOT_SCRIPT", boot_script), \
                 patch.object(mobile_runtime, "is_termux", return_value=True), \
                 patch.dict(os.environ, {"PREFIX": "/data/data/com.termux/files/usr"}, clear=False):
                result = mobile_runtime.configure_boot_autostart(True, True)
                script = boot_script.read_text(encoding="utf-8")
                self.assertTrue(result["enabled"])
                self.assertIn("termux-wake-lock", script)
                self.assertIn("/bin/nexthira-home start", script)
                mobile_runtime.configure_boot_autostart(False, False)
                self.assertFalse(boot_script.exists())

    def test_boot_configuration_rejects_non_boolean_values(self):
        with patch.object(mobile_runtime, "is_termux", return_value=True):
            with self.assertRaisesRegex(ValueError, "boolean"):
                mobile_runtime.configure_boot_autostart("yes", False)


if __name__ == "__main__":
    unittest.main()
