import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class MonitoringBotConfigurationUITests(unittest.TestCase):
    def test_monitoring_bot_configuration_lives_on_monitoring_page_not_ai_gateway(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        monitoring = html.split('id="page-monitoring"', 1)[1].split("</section>", 1)[0]
        ai = html.split('id="page-ai"', 1)[1].split("</section>", 1)[0]
        self.assertIn('id="monitoring-bot-card"', monitoring)
        self.assertNotIn('id="monitoring-bot-card"', ai)
        self.assertIn("bukan token Telegram pada halaman Asisten AI", monitoring)

    def test_dedicated_bot_settings_and_test_controls_are_present(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        for control in (
            "monitoring-bot-form", "monitoring-bot-token", "monitoring-bot-settings-form",
            "monitoring-bot-alert-cpu", "monitoring-bot-alert-memory", "monitoring-bot-alert-disk",
            "monitoring-bot-alert-temperature", "monitoring-bot-send-recovery",
            "monitoring-bot-quiet-enabled", "monitoring-bot-quiet-start", "monitoring-bot-quiet-end",
            "monitoring-bot-test-chat", "monitoring-bot-test-send",
            "monitoring-bot-pairing-list", "monitoring-bot-connection-list",
        ):
            self.assertIn('id="' + control + '"', html)

    def test_dashboard_wires_bot_settings_test_and_per_chat_subscriptions(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        for expected in (
            'api("/api/monitoring-bot/settings"',
            'api("/api/monitoring-bot/test"',
            '"/subscription"',
            "saveMonitoringBotSettings",
            "sendMonitoringBotTest",
        ):
            self.assertIn(expected, js)

    def test_monitoring_bot_styles_and_cache_are_versioned(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        css = (ROOT / "web" / "monitoring-bot.css").read_text(encoding="utf-8")
        worker = (ROOT / "web" / "service-worker.js").read_text(encoding="utf-8")
        self.assertIn("monitoring-bot.css?v=20261230-monitoring-bot-1", html)
        self.assertIn("@media (max-width: 680px)", css)
        self.assertIn("nexthira-shell-v11", worker)
        self.assertIn("monitoring-bot.css?v=20261230-monitoring-bot-1", worker)


if __name__ == "__main__":
    unittest.main()
