import os
import unittest
from unittest.mock import patch

from nexthira_home import os_compat


class OsCompatibilityTests(unittest.TestCase):
    def test_os_release_parser_handles_quotes_and_missing_values(self):
        values = os_compat._parse_os_release(
            'ID=debian\nPRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nID_LIKE=debian\n'
        )
        self.assertEqual(values["ID"], "debian")
        self.assertEqual(values["PRETTY_NAME"], "Debian GNU/Linux 13 (trixie)")
        self.assertEqual(values["ID_LIKE"], "debian")

    @patch.dict(os.environ, {}, clear=True)
    @patch("nexthira_home.os_compat.sys.platform", "linux")
    @patch("nexthira_home.os_compat.shutil.which")
    def test_termux_is_detected_from_pkg_path_without_prefix_variables(self, which):
        which.side_effect = lambda name: (
            "/data/data/com.termux/files/usr/bin/pkg"
            if name == "pkg" else None
        )
        self.assertTrue(os_compat._is_termux_runtime({}))

    @patch.dict(os.environ, {"PREFIX": "/data/data/com.termux/files/usr", "TERMUX_VERSION": "0.118"}, clear=True)
    @patch("nexthira_home.os_compat.sys.platform", "linux")
    @patch("nexthira_home.os_compat.platform.system", return_value="Linux")
    @patch("nexthira_home.os_compat.platform.machine", return_value="aarch64")
    @patch("nexthira_home.os_compat.shutil.which")
    @patch("nexthira_home.os_compat.os.geteuid", return_value=10123)
    @patch("nexthira_home.os_compat._read_os_release", return_value={})
    def test_termux_is_detected_as_mobile_and_host_controls_are_disabled(
        self, _release, _uid, which, _machine, _system
    ):
        which.side_effect = lambda name: {
            "pkg": "/data/data/com.termux/files/usr/bin/pkg",
            "sh": "/data/data/com.termux/files/usr/bin/sh",
        }.get(name)
        result = os_compat.detect_environment()
        self.assertEqual(result["mode"], "mobile")
        self.assertEqual(result["os_family"], "android")
        self.assertEqual(result["package_manager"], "pkg")
        for capability in ("user_management", "storage_management", "smart_health",
                           "database_management", "app_store", "power_management",
                           "service_management"):
            self.assertFalse(result["capabilities"][capability]["supported"], capability)
        self.assertTrue(result["capabilities"]["package_updates"]["supported"])
        self.assertTrue(result["capabilities"]["terminal"]["supported"])

    @patch("nexthira_home.os_compat.detect_environment", return_value={"package_manager": "pkg"})
    def test_termux_package_update_uses_pkg(self, _environment):
        self.assertEqual(os_compat.package_update_script(), "pkg update -y && pkg upgrade -y")

    @patch("nexthira_home.os_compat.detect_environment", return_value={"package_manager": "pacman"})
    def test_arch_package_update_uses_pacman(self, _environment):
        self.assertEqual(os_compat.package_update_script(), "pacman -Syu --noconfirm")

    @patch("nexthira_home.os_compat.detect_environment", return_value={"package_manager": "dnf"})
    def test_fedora_package_update_uses_dnf(self, _environment):
        self.assertEqual(os_compat.package_update_script(), "dnf upgrade -y")

    @patch("nexthira_home.os_compat.detect_environment", return_value={"package_manager": "apk"})
    def test_alpine_package_update_uses_apk(self, _environment):
        self.assertEqual(os_compat.package_update_script(), "apk upgrade")

    @patch("nexthira_home.os_compat.detect_environment", return_value={"package_manager": None})
    def test_unsupported_package_manager_fails_clearly(self, _environment):
        with self.assertRaisesRegex(RuntimeError, "No supported package manager"):
            os_compat.package_update_script()


if __name__ == "__main__":
    unittest.main()
