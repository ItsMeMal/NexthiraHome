import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class LocalizationTests(unittest.TestCase):
    def test_english_is_default_and_indonesian_is_available(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="en"', html)
        self.assertIn('id="pref-language"', html)
        self.assertIn('<option value="en">English</option>', html)
        self.assertIn('<option value="id">Bahasa Indonesia</option>', html)

    def test_locale_script_loads_before_dashboard_script(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("/assets/i18n.js"), html.index("/assets/app.js"))

    def test_language_preference_is_persisted_and_dynamic_ui_is_observed(self):
        locale = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
        self.assertIn("prefs.language = next", locale)
        self.assertIn("new MutationObserver", locale)
        self.assertIn('=== "id" ? "id" : "en"', locale)

    def test_service_worker_caches_the_current_localization_assets(self):
        worker = (ROOT / "web" / "service-worker.js").read_text(encoding="utf-8")
        self.assertIn("nexthira-shell-v11", worker)
        self.assertIn("i18n.js?v=20261230-monitoring-bot-1", worker)
        self.assertIn("app.js?v=20261230-monitoring-bot-1", worker)
        self.assertIn("proxmox-monitoring.css?v=20261230-monitoring-bot-1", worker)
        self.assertIn("monitoring-bot.css?v=20261230-monitoring-bot-1", worker)


if __name__ == "__main__":
    unittest.main()
