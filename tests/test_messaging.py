import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from nexthira_home import messaging


class MessagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config_path = Path(self.temp.name) / "messaging.json"
        self.data_dir = Path(self.temp.name) / "data"
        self.config_patch = patch.object(messaging, "CONFIG_PATH", self.config_path)
        self.data_patch = patch.object(messaging, "DATA_DIR", self.data_dir)
        self.config_patch.start()
        self.data_patch.start()

    def tearDown(self):
        self.config_patch.stop()
        self.data_patch.stop()
        self.temp.cleanup()

    def test_config_is_written_with_restricted_permissions(self):
        messaging._write_config({"telegram_enabled": False, "allowed_chats": []})
        self.assertEqual(self.config_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.config_path.parent.stat().st_mode & 0o777, 0o700)

    def test_token_is_never_returned_in_public_status(self):
        messaging._write_config({
            "telegram_token": "123456:secret-token-value",
            "telegram_enabled": True,
            "allowed_chats": [],
        })
        status = messaging._public_status()
        self.assertTrue(status["telegram"]["configured"])
        self.assertNotIn("secret-token-value", json.dumps(status))

    def test_pairing_requires_explicit_dashboard_approval(self):
        pair, created = messaging._record_pairing("telegram", "1001", "1001", "Test User")
        self.assertTrue(created)
        self.assertFalse(messaging._is_allowed("telegram", "1001", "1001"))
        self.assertEqual(pair["platform"], "telegram")
        approved = messaging._approve_pairing(pair["id"])
        self.assertEqual(approved["chat_id"], "1001")
        self.assertTrue(messaging._is_allowed("telegram", "1001", "1001"))

    def test_pairing_reuses_existing_pending_request(self):
        first, created_first = messaging._record_pairing("whatsapp", "628123@s.whatsapp.net", "628123@s.whatsapp.net", "Test")
        second, created_second = messaging._record_pairing("whatsapp", "628123@s.whatsapp.net", "628123@s.whatsapp.net", "Test")
        self.assertTrue(created_first)
        self.assertFalse(created_second)
        self.assertEqual(first["id"], second["id"])

    def test_rejected_pairing_cannot_be_approved(self):
        pair, _ = messaging._record_pairing("telegram", "1002", "1002", "Other")
        messaging._reject_pairing(pair["id"])
        with self.assertRaises(HTTPException):
            messaging._approve_pairing(pair["id"])

    def test_removing_connection_also_removes_its_session(self):
        messaging._write_config({
            "allowed_chats": [{
                "platform": "telegram", "chat_id": "1003", "user_id": "1003",
                "name": "User", "approved_at": "now",
            }],
            "sessions": {"telegram:1003": [{"role": "user", "content": "hello"}]},
        })
        messaging._remove_connection("telegram", "1003")
        data = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(data["allowed_chats"], [])
        self.assertNotIn("telegram:1003", data["sessions"])

    def test_monitoring_subscription_is_scoped_to_the_current_chat(self):
        messaging._write_config({
            "monitoring_subscriptions": [
                {"platform": "telegram", "chat_id": "1001", "user_id": "1001", "enabled": True}
            ]
        })
        messaging._set_monitoring_subscription("whatsapp", "628123@s.whatsapp.net", "628123@s.whatsapp.net", True)
        data = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["monitoring_subscriptions"]), 2)

        messaging._set_monitoring_subscription("whatsapp", "628123@s.whatsapp.net", "628123@s.whatsapp.net", False)
        data = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(
            data["monitoring_subscriptions"],
            [{"platform": "telegram", "chat_id": "1001", "user_id": "1001", "enabled": True}],
        )

    def test_removing_connection_also_removes_monitoring_subscription(self):
        messaging._write_config({
            "allowed_chats": [{
                "platform": "telegram", "chat_id": "1003", "user_id": "1003",
                "name": "User", "approved_at": "now",
            }],
            "monitoring_subscriptions": [{
                "platform": "telegram", "chat_id": "1003", "user_id": "1003", "enabled": True
            }],
        })
        messaging._remove_connection("telegram", "1003")
        data = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(data["monitoring_subscriptions"], [])

    def test_node_major_parser(self):
        self.assertEqual(messaging._node_major("v22.12.0"), 22)
        self.assertEqual(messaging._node_major("v18.20.0"), 18)
        self.assertEqual(messaging._node_major("unknown"), 0)

    def test_messages_are_chunked_within_limit(self):
        parts = messaging._split_message("a" * 9100, 3500)
        self.assertTrue(all(len(part) <= 3500 for part in parts))
        self.assertEqual("".join(parts), "a" * 9100)


if __name__ == "__main__":
    unittest.main()
