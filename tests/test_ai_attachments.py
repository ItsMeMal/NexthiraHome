import base64
import io
import time
import unittest
import zipfile
from unittest.mock import patch

from fastapi import HTTPException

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
        docx_buffer = io.BytesIO()
        with zipfile.ZipFile(docx_buffer, "w") as archive:
            archive.writestr("word/document.xml", (
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body><w:p><w:r><w:t>Deployment notes for NexthiraHome.</w:t></w:r></w:p></w:body></w:document>'
            ))
        docx_attachment = ai_assistant.prepare_agent_attachment(
            "deployment.docx", self.encoded(docx_buffer.getvalue())
        )
        resolved_docx = ai_assistant._resolve_agent_attachments([docx_attachment])
        self.assertIn("Deployment notes for NexthiraHome.", resolved_docx[0][1]["text"])

        xlsx_buffer = io.BytesIO()
        with zipfile.ZipFile(xlsx_buffer, "w") as archive:
            archive.writestr("xl/workbook.xml", (
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Servers" sheetId="1" r:id="rId1"/></sheets></workbook>'
            ))
            archive.writestr("xl/_rels/workbook.xml.rels", (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Target="worksheets/sheet1.xml" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
                '</Relationships>'
            ))
            archive.writestr("xl/sharedStrings.xml", (
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<si><t>Host</t></si><si><t>OS</t></si><si><t>nethira1</t></si><si><t>Debian</t></si>'
                '</sst>'
            ))
            archive.writestr("xl/worksheets/sheet1.xml", (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>'
                '</sheetData></worksheet>'
            ))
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


    def test_common_secrets_are_redacted_from_uploaded_documents(self):
        content = (
            'API_KEY=sk-abcdefghijklmnop\n'
            '"password": "database-secret"\n'
            'token: 123456789:abcdefghijklmnopqrstuvwxyz012345\n'
            'url: https://deploy:supersecret@example.internal\n'
            '-----BEGIN PRIVATE KEY-----\nprivate-key-material\n-----END PRIVATE KEY-----\n'
        )
        attachment = ai_assistant.prepare_agent_attachment("app-config.yaml", self.encoded(content.encode()))
        stored = ai_assistant._resolve_agent_attachments([attachment])[0][1]["text"]
        for secret in ("sk-abcdefghijklmnop", "database-secret", "abcdefghijklmnopqrstuvwxyz012345",
                       "deploy:supersecret", "private-key-material"):
            self.assertNotIn(secret, stored)
        self.assertIn("[REDACTED]", stored)

    def test_private_key_and_env_files_are_rejected(self):
        for name in (".env", ".env.production", "server.pem", "id_rsa", "credentials.json"):
            with self.subTest(name=name), self.assertRaises(HTTPException):
                ai_assistant.prepare_agent_attachment(name, self.encoded(b"private material"))

    def test_project_zip_is_listed_and_source_files_are_extracted(self):
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, "w") as archive:
            archive.writestr("music-scraper-api/package.json", '{"name":"music-scraper-api","scripts":{"start":"node src/index.js"}}')
            archive.writestr("music-scraper-api/README.md", "# Music Scraper API\\nRun with npm start.")
            archive.writestr("music-scraper-api/src/index.js", 'console.log("Music Scraper API");')
            archive.writestr("music-scraper-api/.env", "API_KEY=must-not-be-included")
            archive.writestr("music-scraper-api/node_modules/example/index.js", "ignored dependency")
        attachment = ai_assistant.prepare_agent_attachment("music-scraper-api.zip", self.encoded(archive_buffer.getvalue()))
        extracted = ai_assistant._resolve_agent_attachments([attachment])[0][1]["text"]
        self.assertIn("music-scraper-api/package.json", extracted)
        self.assertIn('console.log("Music Scraper API");', extracted)
        self.assertIn("Run with npm start.", extracted)
        self.assertNotIn("must-not-be-included", extracted)
        self.assertNotIn("ignored dependency", extracted)

    def test_uploads_larger_than_eight_megabytes_are_accepted(self):
        source = b"x" * (8 * 1024 * 1024 + 200_000)
        attachment = ai_assistant.prepare_agent_attachment("large.txt", self.encoded(source))
        self.assertGreater(attachment["size"], 8 * 1024 * 1024)

    def test_images_larger_than_six_megabytes_are_accepted(self):
        image = b"\\x89PNG\\r\\n\\x1a\\n" + b"x" * (6 * 1024 * 1024 + 100)
        attachment = ai_assistant.prepare_agent_attachment("large.png", self.encoded(image))
        self.assertGreater(attachment["size"], 6 * 1024 * 1024)

    def test_filename_is_validated_without_restricting_file_size(self):
        with self.assertRaises(HTTPException):
            ai_assistant.prepare_agent_attachment("../notes.txt", self.encoded(b"notes"))

    def test_multiple_attachments_have_no_artificial_count_limit(self):
        attachments = [
            ai_assistant.prepare_agent_attachment(f"notes-{index}.txt", self.encoded(b"note"))
            for index in range(6)
        ]
        messages = ai_assistant.validate_messages([{
            "role": "user", "content": "", "attachments": attachments
        }])
        self.assertEqual(len(messages), 1)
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
