import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PowerMonitoringUiTests(unittest.TestCase):
    def test_overview_contains_compact_power_summary(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        for element_id in (
            "overview-power-meta",
            "overview-power-status",
            "overview-power-watts",
            "overview-power-today",
            "overview-power-month",
        ):
            self.assertIn(f'id="{element_id}"', html)
        self.assertIn('data-go="monitoring" class="btn btn-sm shrink-0">Detail</button>', html)

    def test_overview_fetches_power_without_blocking_core_refresh(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('api("/api/power").catch(()=>({available:false,readings:[]}))', js)
        self.assertIn("renderOverviewPower(results[5]);", js)

    def test_power_messages_are_never_rendered_as_arbitrary_objects(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('function powerDisplayText(value,fallback)', js)
        self.assertIn('powerDisplayText(data.message,"Pembacaan sensor aktual.', js)
        self.assertNotIn('esc(data&&data.message?data.message:', js)
        self.assertIn("Sensor daya aktual tidak ditemukan.", js)

    def test_estimation_profile_controls_are_available(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        for element_id in (
            "power-estimate-form",
            "power-estimate-enabled",
            "power-estimate-idle",
            "power-estimate-peak",
            "power-estimate-form-status",
            "power-estimate-auto-card",
            "power-estimate-auto-name",
            "power-estimate-auto-summary",
            "power-estimate-confidence",
        ):
            self.assertIn(f'id="{element_id}"', html)

    def test_estimated_mode_is_labeled_and_saved_through_api(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('data.mode==="estimated"', js)
        self.assertIn('api("/api/power/estimate"', js)
        self.assertIn('profile.source==="automatic"', js)
        self.assertIn('status.textContent=estimated?(automatic?"Estimasi otomatis":"Estimasi manual")', js)
        self.assertIn("Tidak perlu mengisi angka manual.", js)


if __name__ == "__main__":
    unittest.main()
