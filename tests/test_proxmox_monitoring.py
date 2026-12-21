import unittest

from nexthira_home.proxmox_monitoring import TIMEFRAMES, collect_monitoring_snapshot


class ProxmoxMonitoringTests(unittest.TestCase):
    def test_timeframes_are_mapped_to_proxmox_rrd_windows(self):
        self.assertEqual(TIMEFRAMES, {"1h": "hour", "24h": "day", "7d": "week", "30d": "month"})

    def test_collects_node_guest_storage_and_history_metrics(self):
        connection = {
            "id": "0123456789abcdef", "label": "Homelab", "url": "https://pve.example:8006",
            "token_id": "nexthira@pam!nexthira", "token_secret": "never-return-this-secret", "verify_tls": False,
        }
        calls = []

        def fake_api(_connection, path):
            calls.append(path)
            if path == "/api2/json/nodes":
                return [{
                    "node": "pve1", "status": "online", "cpu": 0.2, "maxcpu": 4,
                    "mem": 500, "maxmem": 1000, "disk": 200, "maxdisk": 1000, "uptime": 100,
                }]
            if path == "/api2/json/cluster/resources?type=vm":
                return [{
                    "type": "lxc", "vmid": 100, "node": "pve1", "name": "mallss",
                    "status": "running", "cpu": 0.1, "mem": 250, "maxmem": 500,
                    "disk": 400, "maxdisk": 800, "netin": 1024, "netout": 2048,
                }]
            if path == "/api2/json/nodes/pve1/status":
                return {
                    "cpu": 0.25, "uptime": 200, "loadavg": ["0.10", "0.20", "0.30"],
                    "memory": {"used": 600, "total": 1200}, "swap": {"used": 50, "total": 100},
                    "rootfs": {"used": 300, "total": 1500},
                }
            if path == "/api2/json/nodes/pve1/rrddata?timeframe=day&cf=AVERAGE":
                return [{
                    "time": 1790000000, "cpu": 0.3, "memused": 600, "memtotal": 1200,
                    "netin": 12000, "netout": 24000, "diskread": 300, "diskwrite": 400,
                }]
            if path == "/api2/json/nodes/pve1/storage":
                return [{
                    "storage": "local-lvm", "type": "lvmthin", "content": "images,rootdir",
                    "active": 1, "enabled": 1, "shared": 0, "total": 2000, "used": 900, "avail": 1100,
                }]
            raise AssertionError("Unexpected API path: " + path)

        result = collect_monitoring_snapshot([connection], "24h", fake_api)

        self.assertEqual(result["summary"]["online_nodes"], 1)
        self.assertEqual(result["summary"]["guest_count"], 1)
        self.assertEqual(result["summary"]["running_guests"], 1)
        self.assertEqual(result["nodes"][0]["cpu_percent"], 25.0)
        self.assertEqual(result["nodes"][0]["memory_percent"], 50.0)
        self.assertEqual(result["nodes"][0]["swap_used"], 50)
        self.assertEqual(result["nodes"][0]["disk_percent"], 20.0)
        self.assertEqual(result["nodes"][0]["history"][0]["cpu_percent"], 30.0)
        self.assertEqual(result["guests"][0]["memory_percent"], 50.0)
        self.assertEqual(result["storages"][0]["used_percent"], 45.0)
        self.assertNotIn("token_secret", result["connections"][0])
        self.assertTrue(any("rrddata?timeframe=day" in path for path in calls))

    def test_invalid_timeframe_is_rejected(self):
        with self.assertRaises(ValueError):
            collect_monitoring_snapshot([], "all")


if __name__ == "__main__":
    unittest.main()
