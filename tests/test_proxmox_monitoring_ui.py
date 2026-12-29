import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ProxmoxMonitoringUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        cls.js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        cls.css = (ROOT / "web" / "proxmox-monitoring.css").read_text(encoding="utf-8")
        cls.worker = (ROOT / "web" / "service-worker.js").read_text(encoding="utf-8")

    def test_existing_monitoring_controls_and_data_targets_are_preserved(self):
        for element_id in [
            "page-proxmox-monitoring",
            "pve-monitor-timeframe",
            "pve-monitor-refresh",
            "pve-monitor-connection-status",
            "pve-monitor-stat-grid",
            "pve-monitor-node-list",
            "pve-monitor-node-meta",
            "pve-monitor-node",
            "pve-monitor-chart",
            "pve-monitor-storage-count",
            "pve-monitor-storage-list",
            "pve-monitor-guest-count",
            "pve-monitor-guest-list",
        ]:
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', self.html)

    def test_dashboard_has_separate_cluster_sections(self):
        for element_id in [
            "pve-monitor-overall-status",
            "pve-monitor-status-dot",
            "pve-monitor-updated",
            "pve-monitor-node-count",
            "pve-monitor-chart-range",
        ]:
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', self.html)
        for selector in [
            ".pve-monitor-heading",
            ".pve-statusbar",
            ".pve-stat-grid",
            ".pve-monitor-main-grid",
            ".pve-node-card",
            ".pve-storage-grid",
            ".pve-guest-table",
        ]:
            with self.subTest(selector=selector):
                self.assertIn(selector, self.css)

    def test_renderer_uses_proxmox_summary_node_storage_and_guest_metrics(self):
        for key in [
            "connected_count",
            "online_nodes",
            "running_guests",
            "cpu_percent",
            "memory_percent",
            "memory_used",
            "memory_total",
            "load_average",
            "history_error",
            "used_percent",
            "available",
            "guest.memory_percent",
            "guest.disk_percent",
        ]:
            with self.subTest(key=key):
                self.assertIn(key, self.js)

    def test_monitoring_layout_has_responsive_and_reduced_motion_rules(self):
        self.assertIn("@media (max-width: 1199px)", self.css)
        self.assertIn("@media (max-width: 760px)", self.css)
        self.assertIn("@media (max-width: 420px)", self.css)
        self.assertIn("prefers-reduced-motion: reduce", self.css)

    def test_pwa_cache_includes_the_new_stylesheet(self):
        self.assertIn("nexthira-shell-v11", self.worker)
        self.assertIn("proxmox-monitoring.css?v=20261230-monitoring-bot-1", self.worker)


if __name__ == "__main__":
    unittest.main()
