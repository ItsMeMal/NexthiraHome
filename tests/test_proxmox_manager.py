import unittest

from nexthira_home.proxmox_manager import normalize_base_url, validate_token_id, _guest_row


class ProxmoxValidationTests(unittest.TestCase):
    def test_normalize_https_url(self):
        self.assertEqual(normalize_base_url("https://192.168.1.10:8006/"), "https://192.168.1.10:8006")

    def test_reject_plain_http(self):
        with self.assertRaises(ValueError):
            normalize_base_url("http://192.168.1.10:8006")

    def test_reject_url_credentials_and_paths(self):
        for value in ("https://user:pass@pve.local:8006", "https://pve.local:8006/api2/json"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_base_url(value)

    def test_validate_token_id(self):
        self.assertEqual(validate_token_id("root@pam!nexthira"), "root@pam!nexthira")
        with self.assertRaises(ValueError):
            validate_token_id("root@pam")

    def test_guest_resource_is_normalized(self):
        connection = {"id": "0123456789abcdef", "label": "Homelab"}
        guest = _guest_row(connection, {
            "type": "lxc", "vmid": 100, "node": "pve", "name": "mallss",
            "status": "running", "cpu": 0.25, "mem": 512, "maxmem": 1024,
            "disk": 1000, "maxdisk": 2000,
        })
        self.assertEqual(guest["name"], "mallss")
        self.assertEqual(guest["cpu_percent"], 25.0)
        self.assertEqual(guest["connection_label"], "Homelab")


if __name__ == "__main__":
    unittest.main()
