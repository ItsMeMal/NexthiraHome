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
        with patch.object(power_monitoring, "discover_power_sources", return_value=[]), \
             patch.object(power_monitoring, "detect_auto_power_profile", return_value=None):
            status = power_monitoring.read_power_status()
        self.assertFalse(status["available"])
        self.assertEqual(status["readings"], [])
        self.assertEqual(status["mode"], "unavailable")
        self.assertIn("Sensor daya tidak tersedia", status["message"])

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


    def test_auto_profile_detects_hg680p_from_device_tree_model(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "model").write_bytes(b"FiberHome HG680P\x00")
            with patch.object(power_monitoring, "DEVICE_TREE_ROOT", root), \
                 patch.object(power_monitoring, "CPUINFO_FILE", root / "missing-cpuinfo"):
                profile = power_monitoring.detect_auto_power_profile()

        self.assertIsNotNone(profile)
        self.assertEqual(profile["id"], "amlogic-s905x-reference")
        self.assertEqual(profile["source"], "automatic")
        self.assertEqual(profile["idle_watts"], 2.5)
        self.assertEqual(profile["peak_watts"], 5.0)

    def test_auto_profile_detects_hg680p_from_p212_compatible_strings(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "compatible").write_bytes(b"amlogic,p212\\x00amlogic,meson-gxl\\x00")
            missing = root / "missing"
            with patch.multiple(
                power_monitoring,
                DEVICE_TREE_ROOT=root,
                DEVICE_TREE_FALLBACK_ROOT=missing,
                SOC0_ROOT=missing,
                ARMBIAN_BOOT_DIR=missing,
                PROC_CMDLINE_FILE=missing / "cmdline",
                CPUINFO_FILE=missing / "cpuinfo",
            ):
                profile = power_monitoring.detect_auto_power_profile()

        self.assertIsNotNone(profile)
        self.assertEqual(profile["source"], "automatic")
        self.assertEqual(profile["hardware_match"], "Amlogic GXL / P212 (S905X board profile)")

    def test_auto_profile_detects_hg680p_from_armbian_selected_dtb(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "armbianEnv.txt").write_text(
                "dtb_name=/dtb/meson-gxl-s905x-p212.dtb\\n", encoding="utf-8"
            )
            missing = root / "missing"
            with patch.multiple(
                power_monitoring,
                DEVICE_TREE_ROOT=missing,
                DEVICE_TREE_FALLBACK_ROOT=missing / "dt",
                SOC0_ROOT=missing / "soc0",
                ARMBIAN_BOOT_DIR=root,
                PROC_CMDLINE_FILE=missing / "cmdline",
                CPUINFO_FILE=missing / "cpuinfo",
            ):
                profile = power_monitoring.detect_auto_power_profile()

        self.assertIsNotNone(profile)
        self.assertEqual(profile["source"], "automatic")
        self.assertEqual(profile["hardware_match"], "Amlogic S905X / P212")

    def test_hg680p_uses_automatic_estimate_without_manual_watt_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "model").write_bytes(b"FiberHome HG680P\x00")
            db_path = root / "power.sqlite3"
            now = time.time()
            with patch.object(power_monitoring, "DB_FILE", db_path), \
                 patch.object(power_monitoring, "DEVICE_TREE_ROOT", root), \
                 patch.object(power_monitoring, "CPUINFO_FILE", root / "missing-cpuinfo"), \
                 patch.object(power_monitoring, "discover_power_sources", return_value=[]), \
                 patch.object(power_monitoring.psutil, "cpu_percent", return_value=50.0):
                power_monitoring.record_power_sample(now)
                power_monitoring.record_power_sample(now + 30)
                status = power_monitoring.read_power_status(now + 30)

            self.assertEqual(status["mode"], "estimated")
            self.assertEqual(status["estimate_profile"]["source"], "automatic")
            self.assertEqual(status["estimate_profile"]["hardware_match"], "FiberHome HG680P")
            reading = status["readings"][0]
            self.assertAlmostEqual(reading["watts"], 3.75, places=2)
            self.assertAlmostEqual(reading["energy_kwh"], 0.000031, places=6)
            self.assertIn("2–3 W", status["message"])
            self.assertIn("Profil otomatis", reading["provider"])

    def test_cpu_load_estimate_calculates_watts_and_accumulates_energy(self):
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "power.sqlite3"
            now = time.time()
            with patch.object(power_monitoring, "DB_FILE", db_path), \
                 patch.object(power_monitoring, "discover_power_sources", return_value=[]), \
                 patch.object(power_monitoring, "detect_auto_power_profile", return_value=None), \
                 patch.object(power_monitoring.psutil, "cpu_percent", return_value=50.0):
                config = power_monitoring.save_estimate_config(True, 2.0, 10.0)
                self.assertTrue(config["enabled"])
                power_monitoring.record_power_sample(now)
                power_monitoring.record_power_sample(now + 30)
                status = power_monitoring.read_power_status(now + 30)

            self.assertEqual(status["mode"], "estimated")
            self.assertTrue(status["available"])
            self.assertEqual(len(status["readings"]), 1)
            reading = status["readings"][0]
            self.assertAlmostEqual(reading["watts"], 6.0, places=2)
            self.assertAlmostEqual(reading["energy_kwh"], 0.00005, places=7)
            self.assertIn("estimasi", status["message"].lower())

    def test_estimation_is_disabled_until_a_profile_is_configured(self):
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "power.sqlite3"
            with patch.object(power_monitoring, "DB_FILE", db_path), \
                 patch.object(power_monitoring, "discover_power_sources", return_value=[]), \
                 patch.object(power_monitoring, "detect_auto_power_profile", return_value=None):
                status = power_monitoring.read_power_status()
            self.assertFalse(status["available"])
            self.assertFalse(status["estimate_config"]["enabled"])
            self.assertFalse(status["estimate_config"]["configured"])
            self.assertEqual(status["readings"], [])

    def test_estimation_profile_validation_requires_ordered_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "power.sqlite3"
            with patch.object(power_monitoring, "DB_FILE", db_path):
                with self.assertRaisesRegex(ValueError, "lebih besar"):
                    power_monitoring.save_estimate_config(True, 8.0, 8.0)
                with self.assertRaisesRegex(ValueError, "Isi daya idle"):
                    power_monitoring.save_estimate_config(True, None, None)
                with self.assertRaisesRegex(ValueError, "5000"):
                    power_monitoring.save_estimate_config(True, 2.0, 5001.0)

    def test_estimation_does_not_accumulate_while_disabled(self):
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "power.sqlite3"
            now = time.time()
            with patch.object(power_monitoring, "DB_FILE", db_path), \
                 patch.object(power_monitoring, "discover_power_sources", return_value=[]), \
                 patch.object(power_monitoring.psutil, "cpu_percent", return_value=50.0):
                power_monitoring.save_estimate_config(True, 2.0, 10.0)
                power_monitoring.record_power_sample(now)
                power_monitoring.save_estimate_config(False, 2.0, 10.0)
                power_monitoring.save_estimate_config(True, 2.0, 10.0)
                power_monitoring.record_power_sample(now + 30)
                status = power_monitoring.read_power_status(now + 30)

            self.assertEqual(status["mode"], "estimated")
            self.assertEqual(status["readings"][0]["energy_kwh"], 0.0)

    def test_real_hardware_sensor_takes_precedence_over_estimation(self):
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "power.sqlite3"
            now = time.time()
            source = self._source(1_000_000_000)
            sources = []
            with patch.object(power_monitoring, "DB_FILE", db_path), \
                 patch.object(power_monitoring, "discover_power_sources", side_effect=lambda: sources), \
                 patch.object(power_monitoring, "detect_auto_power_profile", return_value=None), \
                 patch.object(power_monitoring.psutil, "cpu_percent", return_value=50.0):
                power_monitoring.save_estimate_config(True, 2.0, 10.0)
                power_monitoring.record_power_sample(now)
                sources.append(source)
                source["raw_value"] = 1_600_000_000
                power_monitoring.record_power_sample(now + 30)
                measured = power_monitoring.read_power_status(now + 30)
                sources.clear()
                power_monitoring.record_power_sample(now + 60)
                estimated = power_monitoring.read_power_status(now + 60)

            self.assertEqual(measured["mode"], "measured")
            self.assertEqual(measured["readings"][0]["provider"], "Test provider")
            self.assertEqual(estimated["mode"], "estimated")
            self.assertEqual(estimated["readings"][0]["energy_kwh"], 0.0)

if __name__ == "__main__":
    unittest.main()
