import asyncio
import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from nexthira_home import ai_assistant, messaging


class MessagingTests(unittest.TestCase):
    def setUp(self):
        with ai_assistant._PENDING_AGENT_ATTACHMENTS_LOCK:
            ai_assistant._PENDING_AGENT_ATTACHMENTS.clear()
        self.temp = tempfile.TemporaryDirectory()
        self.config_path = Path(self.temp.name) / "messaging.json"
        self.data_dir = Path(self.temp.name) / "data"
        self.config_patch = patch.object(messaging, "CONFIG_PATH", self.config_path)
        self.data_patch = patch.object(messaging, "DATA_DIR", self.data_dir)
        self.config_patch.start()
        self.data_patch.start()

    def tearDown(self):
        with ai_assistant._PENDING_AGENT_ATTACHMENTS_LOCK:
            ai_assistant._PENDING_AGENT_ATTACHMENTS.clear()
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

    def test_monitoring_commands_are_not_intercepted_by_ai_messaging_gateway(self):
        messaging._write_config({
            "allowed_chats": [{
                "platform": "telegram", "chat_id": "1004", "user_id": "1004",
                "name": "User", "approved_at": "now",
            }]
        })
        with patch.object(messaging, "_send_channel", new_callable=AsyncMock) as send, \
             patch.object(messaging, "_agent_reply", new_callable=AsyncMock) as agent:
            asyncio.run(messaging._handle_incoming("telegram", "1004", "1004", "User", "/status"))
        send.assert_awaited_once()
        self.assertIn("Unknown AI Agent command", send.await_args.args[2])
        agent.assert_not_awaited()

    def test_ai_agent_welcome_is_not_a_monitoring_menu(self):
        messaging._write_config({
            "allowed_chats": [{
                "platform": "telegram", "chat_id": "1005", "user_id": "1005",
                "name": "User", "approved_at": "now",
            }]
        })
        with patch.object(messaging, "_send_channel", new_callable=AsyncMock) as send:
            asyncio.run(messaging._handle_incoming("telegram", "1005", "1005", "User", "/start"))
        self.assertIn("NexthiraHome AI Agent is ready", send.await_args.args[2])
        self.assertNotIn("CPU", send.await_args.args[2])

    def test_telegram_document_is_forwarded_to_the_agent(self):
        update = {
            "message": {
                "chat": {"id": 1201, "type": "private"},
                "from": {"id": 1201, "first_name": "Test"},
                "document": {"file_id": "telegram-file", "file_name": "notes.txt", "file_size": 5},
                "caption": "Review this file.",
            }
        }
        attachment = {"id": "attachment-reference-123456", "name": "notes.txt"}
        with patch.object(messaging, "_is_allowed", return_value=True), \
             patch.object(messaging, "_read_config", return_value={"telegram_token": "bot-token"}), \
             patch.object(messaging, "_download_telegram_file", return_value=b"notes") as download, \
             patch.object(messaging, "_prepare_gateway_attachment", return_value=attachment) as prepare, \
             patch.object(messaging, "_handle_incoming", new_callable=AsyncMock) as incoming:
            asyncio.run(messaging._handle_telegram_update(update))
        download.assert_called_once_with("bot-token", "telegram-file")
        prepare.assert_called_once_with("notes.txt", b"notes")
        incoming.assert_awaited_once()
        self.assertEqual(incoming.await_args.args[0:5], ("telegram", "1201", "1201", "Test", "Review this file."))
        self.assertEqual(incoming.await_args.args[5], [attachment])

    def test_telegram_document_larger_than_eight_megabytes_is_forwarded(self):
        update = {
            "message": {
                "chat": {"id": 1204, "type": "private"},
                "from": {"id": 1204, "first_name": "Test"},
                "document": {
                    "file_id": "large-telegram-file",
                    "file_name": "music-scraper-api.zip",
                    "file_size": 8 * 1024 * 1024 + 1,
                },
            }
        }
        attachment = {"id": "large-attachment-reference-123", "name": "music-scraper-api.zip"}
        with patch.object(messaging, "_is_allowed", return_value=True), \\
             patch.object(messaging, "_read_config", return_value={"telegram_token": "bot-token"}), \\
             patch.object(messaging, "_download_telegram_file", return_value=b"PK\\x03\\x04archive") as download, \\
             patch.object(messaging, "_prepare_gateway_attachment", return_value=attachment) as prepare, \\
             patch.object(messaging, "_handle_incoming", new_callable=AsyncMock) as incoming:
            asyncio.run(messaging._handle_telegram_update(update))
        download.assert_called_once_with("bot-token", "large-telegram-file")
        prepare.assert_called_once()
        incoming.assert_awaited_once()
        self.assertEqual(incoming.await_args.args[5], [attachment])

    def test_unpaired_telegram_media_is_not_downloaded(self):
        update = {
            "message": {
                "chat": {"id": 1202, "type": "private"},
                "from": {"id": 1202, "first_name": "Waiting"},
                "photo": [{"file_id": "private-photo", "file_size": 50}],
            }
        }
        with patch.object(messaging, "_is_allowed", return_value=False), \
             patch.object(messaging, "_download_telegram_file") as download, \
             patch.object(messaging, "_handle_incoming", new_callable=AsyncMock) as incoming:
            asyncio.run(messaging._handle_telegram_update(update))
        download.assert_not_called()
        incoming.assert_awaited_once()
        self.assertIn("attached file", incoming.await_args.args[4].lower())

    def test_whatsapp_media_event_is_converted_into_an_agent_attachment(self):
        encoded = base64.b64encode(b"WhatsApp document content").decode("ascii")
        event = {
            "event": "message",
            "chat_id": "628123@s.whatsapp.net",
            "name": "WhatsApp User",
            "text": "Summarize this.",
            "attachment": {"name": "notes.txt", "data": encoded},
        }

        class FakeStdout:
            def __init__(self):
                self.lines = [(json.dumps(event) + "\n").encode("utf-8"), b""]
            async def readline(self):
                return self.lines.pop(0)

        class FakeProcess:
            stdout = FakeStdout()

        descriptor = {"id": "wa-attachment-reference-123", "name": "notes.txt"}
        with patch.object(messaging, "_is_allowed", return_value=True), \
             patch.object(ai_assistant, "prepare_agent_attachment", return_value=descriptor) as prepare, \
             patch.object(messaging, "_handle_incoming", new_callable=AsyncMock) as incoming:
            asyncio.run(messaging._read_whatsapp_events(FakeProcess()))
        prepare.assert_called_once_with("notes.txt", encoded)
        incoming.assert_awaited_once()
        self.assertEqual(incoming.await_args.args[0], "whatsapp")
        self.assertEqual(incoming.await_args.args[5], [descriptor])

    def test_agent_reply_passes_gateway_attachments_through_shared_validation(self):
        attachment = ai_assistant.prepare_agent_attachment(
            "gateway.txt", base64.b64encode(b"Gateway file text").decode("ascii")
        )
        with patch.object(ai_assistant, "complete_agent_chat", return_value={"message": "File analyzed."}) as complete:
            answer = asyncio.run(messaging._agent_reply("telegram", "1203", "Analyze it.", [attachment]))
        self.assertEqual(answer, "File analyzed.")
        validated = complete.call_args.args[0]
        self.assertIn("Gateway file text", validated[0]["content"])
        stored = json.loads(self.config_path.read_text(encoding="utf-8"))
        saved = stored["sessions"]["telegram:1203"][0]
        self.assertEqual(saved["attachments"][0]["id"], attachment["id"])
        self.assertGreater(saved["attachments_expires_at"], 0)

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
