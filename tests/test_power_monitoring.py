import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from nexthira_home import power_monitoring


class PowerMonitoringTests(unittest.TestCase):
    def _source(self, raw_value, kind="energy_counter", max_range=None):
        return {
            "id": "test:package",
            "label": "Test package",
            "provider": "Test provider",
            "kind": kind,
            "scope": "CPU / SoC package",
            "raw_value": raw_value,
            "max_range": max_range,
        }

    def test_discovers_hwmon_and_top_level_powercap_sources(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            powercap = root / "powercap" / "intel-rapl:0"
            powercap.mkdir(parents=True)
            (powercap / "name").write_text("package-0", encoding="utf-8")
            (powercap / "energy_uj").write_text("1000000", encoding="utf-8")
            (powercap / "max_energy_range_uj").write_text("10000000000", encoding="utf-8")

            hwmon = root / "hwmon" / "hwmon0"
            hwmon.mkdir(parents=True)
            (hwmon / "name").write_text("ina3221", encoding="utf-8")
            (hwmon / "power1_input").write_text("12500000", encoding="utf-8")
            (hwmon / "power1_label").write_text("system_input", encoding="utf-8")

            with patch.object(power_monitoring, "POWER_CAP_ROOT", root / "powercap"), \
                 patch.object(power_monitoring, "HWMON_ROOT", root / "hwmon"):
                sources = power_monitoring.discover_power_sources()

            self.assertEqual(len(sources), 2)
            powercap_source = next(item for item in sources if item["kind"] == "energy_counter")
            hwmon_source = next(item for item in sources if item["kind"] == "instant_power")
            self.assertEqual(powercap_source["scope"], "CPU / SoC package")
            self.assertEqual(hwmon_source["provider"], "Linux hwmon")
            self.assertEqual(hwmon_source["raw_value"], 12500000)

    def test_powercap_counter_calculates_watts_and_kwh(self):
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "power.sqlite3"
            now = time.time()
            source = self._source(2_000_000_000)
            with patch.object(power_monitoring, "DB_FILE", db_path), \
                 patch.object(power_monitoring, "discover_power_sources", return_value=[source]):
                power_monitoring.record_power_sample(now)
                source["raw_value"] = 3_800_000_000
                power_monitoring.record_power_sample(now + 30)
                status = power_monitoring.read_power_status(now + 30)

            reading = status["readings"][0]
            self.assertAlmostEqual(reading["watts"], 60.0, places=2)
            self.assertAlmostEqual(reading["energy_kwh"], 0.0005, places=6)

    def test_hwmon_power_integrates_only_short_sampling_intervals(self):
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "power.sqlite3"
            now = time.time()
            source = self._source(10_000_000, kind="instant_power")
            with patch.object(power_monitoring, "DB_FILE", db_path), \
                 patch.object(power_monitoring, "discover_power_sources", return_value=[source]):
                power_monitoring.record_power_sample(now)
                source["raw_value"] = 20_000_000
                power_monitoring.record_power_sample(now + 30)
                status = power_monitoring.read_power_status(now + 30)

            reading = status["readings"][0]
            self.assertAlmostEqual(reading["watts"], 20.0, places=2)
            self.assertAlmostEqual(reading["energy_kwh"], 0.000125, places=6)

    def test_missing_sensors_are_reported_without_estimated_values(self):
        with patch.object(power_monitoring, "discover_power_sources", return_value=[]):
            status = power_monitoring.read_power_status()
        self.assertFalse(status["available"])
        self.assertEqual(status["readings"], [])
        self.assertIn("tidak mengekspos", status["message"])

    def test_instantaneous_sensor_does_not_extrapolate_across_long_gaps(self):
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "power.sqlite3"
            now = time.time()
            source = self._source(15_000_000, kind="instant_power")
            with patch.object(power_monitoring, "DB_FILE", db_path), \
                 patch.object(power_monitoring, "discover_power_sources", return_value=[source]):
                power_monitoring.record_power_sample(now)
                source["raw_value"] = 15_000_000
                power_monitoring.record_power_sample(now + 600)
                status = power_monitoring.read_power_status(now + 600)
            self.assertEqual(status["readings"][0]["energy_kwh"], 0.0)


if __name__ == "__main__":
    unittest.main()
