from pathlib import Path
import unittest


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class InstallerOutputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = (REPOSITORY_ROOT / "install.sh").read_text(encoding="utf-8")

    def function_body(self, name: str, next_marker: str) -> str:
        start = self.script.index(f"{name}() {{")
        end = self.script.index(next_marker, start)
        return self.script[start:end]

    def test_new_password_is_not_printed_mid_installation(self):
        body = self.function_body("create_credentials", "\nshow_install_summary()")
        self.assertIn('INITIAL_ADMIN_PASSWORD="$ADMIN_PASSWORD"', body)
        self.assertIn("INITIAL_ADMIN_PASSWORD_CREATED=1", body)
        self.assertNotIn("echo \"NEXTHIRA HOME ADMIN PASSWORD", body)
        self.assertIn('chmod 0600 "$CONFIG_DIR/password.hash"', body)

    def test_final_summary_highlights_new_password(self):
        body = self.function_body("show_install_summary", "\ninstaller_exit_notice()")
        self.assertIn('printf \'  %b %s %b\\n\' "$highlight" "$INITIAL_ADMIN_PASSWORD" "$reset"', body)
        self.assertIn("SIMPAN PASSWORD INI SEKARANG.", body)
        self.assertIn("tidak akan ditampilkan lagi", body)
        self.assertIn("Password admin lama tetap dipakai", body)

    def test_password_is_shown_after_termux_service_starts(self):
        start = self.script.index('    "$PREFIX/bin/nexthira-home" start')
        summary = self.script.index('show_install_summary "Android / Termux"')
        exit_termux = self.script.index("  exit 0", summary)
        self.assertLess(start, summary)
        self.assertLess(summary, exit_termux)

    def test_password_is_shown_after_linux_service_check(self):
        service_check = self.script.index('systemctl is-active --quiet "$APP_NAME" ||')
        summary = self.script.index('show_install_summary "$OS_ID ($PACKAGE_MANAGER)"')
        self.assertLess(service_check, summary)

    def test_failed_install_does_not_hide_a_password_already_created(self):
        self.assertIn("trap installer_exit_notice EXIT", self.script)
        handler = self.function_body("installer_exit_notice", "\nwrite_termux_environment()")
        self.assertIn('"$INITIAL_ADMIN_PASSWORD"', handler)
        self.assertIn('"$exit_code" -ne 0', handler)


if __name__ == "__main__":
    unittest.main()
