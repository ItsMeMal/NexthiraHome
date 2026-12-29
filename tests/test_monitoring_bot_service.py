import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from nexthira_home import monitoring_bot_service as service


class MonitoringBotServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.config_path = Path(self.temporary.name) / "monitoring-bot.json"
        self.config_patch = patch.object(service, "CONFIG_PATH", self.config_path)
        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)
        service._RUNTIME.update({
            "connected": False, "bot_username": "", "last_error": "", "last_update_at": ""
        })
        service._SENSOR_LAST.clear()

    def test_keyboard_uses_callback_buttons_for_monitoring_sections(self):
        keyboard = service._keyboard()["inline_keyboard"]
        callbacks = [button["callback_data"] for row in keyboard for button in row]
        self.assertIn("monitor:status", callbacks)
        self.assertIn("monitor:battery", callbacks)
        self.assertIn("monitor:subscribe", callbacks)
        self.assertIn("monitor:unsubscribe", callbacks)
        self.assertGreaterEqual(len(callbacks), 14)

    def test_report_format_escapes_untrusted_text(self):
        result = service._format_report("/status", "<server>&bad\nCPU: 25.0%")
        self.assertIn("&lt;server&gt;&amp;bad", result)
        self.assertIn("<b>CPU</b>", result)
        self.assertIn("<code>25.0%</code>", result)
        self.assertNotIn("<server>", result)

    def test_pairing_is_separate_and_requires_dashboard_approval(self):
        pairing, created = service._record_pairing("1001", "1001", "Homelab Owner")
        self.assertTrue(created)
        self.assertFalse(service._is_allowed("1001", "1001"))
        repeated, created_again = service._record_pairing("1001", "1001", "Homelab Owner")
        self.assertFalse(created_again)
        self.assertEqual(repeated["id"], pairing["id"])

        approved = service._approve_pairing(pairing["id"])
        self.assertEqual(approved["chat_id"], "1001")
        self.assertTrue(service._is_allowed("1001", "1001"))
        self.assertFalse(service._is_allowed("1001", "different-user"))

    def test_subscription_is_stored_in_standalone_bot_config(self):
        service._set_subscription("1001", True)
        service._set_subscription("1002", True)
        service._set_subscription("1001", False)
        data = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(data["subscriptions"], ["1002"])

    def test_token_is_private_and_never_returned_by_status(self):
        token = "123456:abcdefghijklmnopqrstuvwxyz_012345"
        with patch.object(service, "_telegram_api", side_effect=[
            {"id": 1, "is_bot": True, "username": "nxh_monitor_bot"},
            True,
            True,
        ]) as telegram:
            result = service._save_token(token)
        self.assertEqual(result["bot_username"], "nxh_monitor_bot")
        self.assertEqual([call.args[1] for call in telegram.call_args_list], [
            "getMe", "deleteWebhook", "setMyCommands"
        ])
        self.assertEqual(os.stat(self.config_path).st_mode & 0o777, 0o600)
        status = service._public_status()
        self.assertTrue(status["configured"])
        self.assertNotIn("token", status)
        self.assertEqual(json.loads(self.config_path.read_text())["token"], token)

    def test_removing_a_chat_removes_only_its_subscription(self):
        service._write_config({
            "allowed_chats": [
                {"chat_id": "1001", "user_id": "1001", "name": "One"},
                {"chat_id": "1002", "user_id": "1002", "name": "Two"},
            ],
            "subscriptions": ["1001", "1002"],
        })
        service._write_config({
            **service._read_config(),
            "allowed_chats": [row for row in service._allowed_chats() if row["chat_id"] != "1001"],
            "subscriptions": ["1002"],
        })
        self.assertEqual([row["chat_id"] for row in service._allowed_chats()], ["1002"])
        self.assertEqual(service._read_config()["subscriptions"], ["1002"])

    def test_disabled_bot_public_status_does_not_claim_connected(self):
        service._write_config({"token": "fake-token", "enabled": False, "allowed_chats": []})
        service._RUNTIME["connected"] = True
        self.assertFalse(service._public_status()["enabled"])
        self.assertFalse(service._public_status()["connected"])


class MonitoringBotMessageFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.config_patch = patch.object(service, "CONFIG_PATH", Path(self.temporary.name) / "config.json")
        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)
        service._write_config({"token": "not-used", "enabled": True})
        service._SENSOR_LAST.clear()

    async def test_unapproved_chat_gets_pairing_prompt_without_telemetry(self):
        update = {
            "message": {
                "chat": {"id": 2001, "type": "private"},
                "from": {"id": 2001, "first_name": "New User"},
                "text": "/status",
            }
        }
        with patch.object(service, "_send_message", new_callable=AsyncMock) as send, \
             patch.object(service.monitoring_bot, "build_response") as read:
            await service._handle_update(update)
        send.assert_awaited_once()
        self.assertIn("Approval required", send.await_args.args[1])
        read.assert_not_called()
        self.assertFalse(service._is_allowed("2001", "2001"))

    async def test_approved_chat_gets_formatted_status_and_inline_menu(self):
        pairing, _ = service._record_pairing("2002", "2002", "Owner")
        service._approve_pairing(pairing["id"])
        update = {
            "message": {
                "chat": {"id": 2002, "type": "private"},
                "from": {"id": 2002, "first_name": "Owner"},
                "text": "/status",
            }
        }
        with patch.object(service.monitoring_bot, "build_response", return_value="host-a\nCPU: 20.0%\nRAM: 40.0%"), \
             patch.object(service, "_send_message", new_callable=AsyncMock) as send:
            await service._handle_update(update)
        send.assert_awaited_once()
        text = send.await_args.args[1]
        self.assertIn("host-a", text)
        self.assertIn("<b>CPU</b>", text)
        self.assertIn("reply_markup", send.await_args.kwargs)
        self.assertIn("inline_keyboard", send.await_args.kwargs["reply_markup"])


if __name__ == "__main__":
    unittest.main()
