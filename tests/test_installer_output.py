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

    def test_android_installation_fails_closed_before_linux_path(self):
        self.assertIn("def is_android_runtime()", self.script)
        self.assertIn("def resolve_termux_prefix()", self.script)
        self.assertIn("/data/data/com.termux/files/usr", self.script)
        android_guard = self.script.index("if is_android_runtime && ! is_termux; then")
        linux_root_check = self.script.index('if [[ "$(id -u)" -ne 0 ]]')
        self.assertLess(android_guard, linux_root_check)

        bootstrap = (REPOSITORY_ROOT / "install-curl.sh").read_text(encoding="utf-8")
        self.assertIn("def is_android_runtime()", bootstrap)
        self.assertIn("def resolve_termux_prefix()", bootstrap)
        self.assertLess(
            bootstrap.index("if is_android_runtime && ! is_termux; then"),
            bootstrap.index('if [[ "$(uname -s)" != "Linux" ]]')
        )

    def test_installer_provisions_python_and_node_runtime(self):
        for dependency in ("python3-venv", "python3-pip", "nodejs-lts npm", "nodejs npm"):
            self.assertIn(dependency, self.script)
        self.assertIn("Node.js 24 LTS", self.script)
        self.assertIn("setup_24.x", self.script)
        self.assertIn("node_runtime_ready()", self.script)
        self.assertIn("WhatsApp bridge disabled", self.script)
        self.assertIn("Python installation failed", self.script)

    def test_new_password_is_not_printed_mid_installation(self):
        body = self.function_body("create_credentials", "\nshow_install_summary()")
        self.assertIn('INITIAL_ADMIN_PASSWORD="$ADMIN_PASSWORD"', body)
        self.assertIn("INITIAL_ADMIN_PASSWORD_CREATED=1", body)
        self.assertNotIn("echo \"NEXTHIRA HOME ADMIN PASSWORD", body)
        self.assertIn('chmod 0600 "$CONFIG_DIR/password.hash"', body)

    def test_final_summary_highlights_new_password(self):
        body = self.function_body("show_install_summary", "\ninstaller_exit_notice()")
        self.assertIn('printf \'  >>> %s <<<\\n\' "$INITIAL_ADMIN_PASSWORD"', body)
        self.assertIn("Simpan password ini sekarang.", body)
        self.assertIn("pada instalasi pertama", body)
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
