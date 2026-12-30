import base64
import io
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from docx import Document
from openpyxl import Workbook

from nexthira_home import ai_assistant


class AIAgentAttachmentTests(unittest.TestCase):
    def setUp(self):
        with ai_assistant._PENDING_AGENT_ATTACHMENTS_LOCK:
            ai_assistant._PENDING_AGENT_ATTACHMENTS.clear()

    def tearDown(self):
        with ai_assistant._PENDING_AGENT_ATTACHMENTS_LOCK:
            ai_assistant._PENDING_AGENT_ATTACHMENTS.clear()

    @staticmethod
    def encoded(value: bytes) -> str:
        return base64.b64encode(value).decode("ascii")

    def test_documents_are_extracted_and_attached_to_user_context(self):
        source = b"# Homelab\n\nThe server runs Debian and uses systemd."
        attachment = ai_assistant.prepare_agent_attachment("notes.md", self.encoded(source))
        messages = ai_assistant.validate_messages([{
            "role": "user",
            "content": "Summarize this note.",
            "attachments": [attachment],
        }])
        self.assertIn("The server runs Debian and uses systemd.", messages[0]["content"])
        self.assertEqual(messages[0]["agent_user_text"], "Summarize this note.")
        self.assertNotIn("agent_user_text", ai_assistant._provider_request.__code__.co_varnames)

    def test_docx_and_xlsx_files_are_extracted(self):
        document = Document()
        document.add_paragraph("Deployment notes for NexthiraHome.")
        docx_buffer = io.BytesIO()
        document.save(docx_buffer)
        docx_attachment = ai_assistant.prepare_agent_attachment(
            "deployment.docx", self.encoded(docx_buffer.getvalue())
        )
        self.assertEqual(docx_attachment["kind"], "document")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Servers"
        sheet.append(["Host", "OS"])
        sheet.append(["nethira1", "Debian"])
        xlsx_buffer = io.BytesIO()
        workbook.save(xlsx_buffer)
        xlsx_attachment = ai_assistant.prepare_agent_attachment(
            "inventory.xlsx", self.encoded(xlsx_buffer.getvalue())
        )
        resolved = ai_assistant._resolve_agent_attachments([xlsx_attachment])
        self.assertIn("nethira1 | Debian", resolved[0][1]["text"])
        messages = ai_assistant.validate_messages([{
            "role": "user", "content": "Read the spreadsheet.", "attachments": [xlsx_attachment]
        }])
        self.assertIn("nethira1 | Debian", messages[0]["content"])

    def test_supported_image_is_forwarded_as_vision_input(self):
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/n6kAAAAASUVORK5CYII="
        )
        attachment = ai_assistant.prepare_agent_attachment("diagram.png", self.encoded(png))
        messages = ai_assistant.validate_messages([{
            "role": "user", "content": "Describe this diagram.", "attachments": [attachment]
        }])
        parts = messages[0]["content"]
        self.assertEqual(parts[0]["type"], "text")
        self.assertEqual(parts[1]["type"], "image_url")
        self.assertTrue(parts[1]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertEqual(messages[0]["agent_user_text"], "Describe this diagram.")

    def test_private_key_and_env_files_are_rejected(self):
        for name in (".env", ".env.production", "server.pem", "id_rsa", "credentials.json"):
            with self.subTest(name=name), self.assertRaises(HTTPException):
                ai_assistant.prepare_agent_attachment(name, self.encoded(b"private material"))

    def test_unsupported_binary_files_are_rejected(self):
        with self.assertRaises(HTTPException) as error:
            ai_assistant.prepare_agent_attachment("archive.zip", self.encoded(b"PK\x03\x04archive"))
        self.assertEqual(error.exception.status_code, 415)

    def test_file_size_and_filename_are_validated(self):
        with self.assertRaises(HTTPException):
            ai_assistant.prepare_agent_attachment("../notes.txt", self.encoded(b"notes"))
        oversized = b"x" * (ai_assistant.MAX_AGENT_FILE_BYTES + 1)
        with self.assertRaises(HTTPException) as error:
            ai_assistant.prepare_agent_attachment("large.txt", self.encoded(oversized))
        self.assertEqual(error.exception.status_code, 413)

    def test_message_limits_attachment_count_and_image_size(self):
        with self.assertRaises(HTTPException):
            ai_assistant.validate_messages([{
                "role": "user", "content": "", "attachments": [{"id": "fake"}] * 6
            }])
        with self.assertRaises(HTTPException):
            ai_assistant.validate_messages([{"role": "user", "content": ""}])

    def test_expired_attachment_requires_reupload(self):
        attachment = ai_assistant.prepare_agent_attachment("notes.txt", self.encoded(b"temporary note"))
        with ai_assistant._PENDING_AGENT_ATTACHMENTS_LOCK:
            ai_assistant._PENDING_AGENT_ATTACHMENTS[attachment["id"]]["expires_at"] = time.time() - 1
        with self.assertRaises(HTTPException) as error:
            ai_assistant.validate_messages([{
                "role": "user", "content": "Analyze it.", "attachments": [attachment]
            }])
        self.assertEqual(error.exception.status_code, 410)

    def test_attachment_delete_releases_temporary_storage(self):
        attachment = ai_assistant.prepare_agent_attachment("notes.txt", self.encoded(b"temporary note"))
        self.assertTrue(ai_assistant.delete_agent_attachment(attachment["id"]))
        self.assertFalse(ai_assistant.delete_agent_attachment(attachment["id"]))
        self.assertEqual(ai_assistant._resolve_agent_attachments([]), [])

    def test_provider_payload_does_not_receive_internal_user_intent_metadata(self):
        attachment = ai_assistant.prepare_agent_attachment("notes.txt", self.encoded(b"safe document text"))
        messages = ai_assistant.validate_messages([{
            "role": "user", "content": "Review this file.", "attachments": [attachment]
        }])
        from io import BytesIO

        class FakeResponse(BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                self.close()

        body = b'{"choices":[{"message":{"content":"Reviewed."}}]}'
        config = {"base_url": "https://api.example.com/v1", "model": "model", "api_key": ""}
        with patch.object(ai_assistant, "_validate_resolved_target"), \
             patch("nexthira_home.ai_assistant.urllib.request.urlopen", return_value=FakeResponse(body)) as opened:
            ai_assistant._provider_request(config, messages)
        import json
        payload = json.loads(opened.call_args.args[0].data.decode("utf-8"))
        self.assertNotIn("agent_user_text", payload["messages"][0])
        self.assertIn("safe document text", payload["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()
