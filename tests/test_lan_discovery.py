import unittest

from fastapi import HTTPException

from nexthira_home.lan_discovery import magic_packet, selected_network


class LanDiscoveryTests(unittest.TestCase):
    def test_magic_packet_format(self):
        packet = magic_packet("AA:BB:CC:DD:EE:FF")
        self.assertEqual(len(packet), 102)
        self.assertEqual(packet[:6], b"\xff" * 6)
        self.assertEqual(packet[6:], bytes.fromhex("AABBCCDDEEFF") * 16)

    def test_invalid_mac_is_rejected(self):
        with self.assertRaises(ValueError):
            magic_packet("not-a-mac")

    def test_non_private_or_large_network_is_rejected(self):
        for cidr in ("8.8.8.0/24", "10.0.0.0/16"):
            with self.subTest(cidr=cidr):
                with self.assertRaises(HTTPException):
                    selected_network(cidr)


if __name__ == "__main__":
    unittest.main()
