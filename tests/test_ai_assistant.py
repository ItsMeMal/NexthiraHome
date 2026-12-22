import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from nexthira_home import ai_assistant


class AIAssistantTests(unittest.TestCase):
    def test_base_url_allows_https_and_private_http(self):
        self.assertEqual(ai_assistant.validate_base_url("https://api.example.com/v1/"), "https://api.example.com/v1")
        self.assertEqual(ai_assistant.validate_base_url("http://127.0.0.1:11434/v1"), "http://127.0.0.1:11434/v1")
        self.assertEqual(ai_assistant.validate_base_url("http://192.168.1.20:11434/v1"), "http://192.168.1.20:11434/v1")

    def test_base_url_rejects_public_http_and_credentials(self):
        for value in ("http://api.example.com/v1", "https://user:pass@example.com/v1", "ftp://example.com/v1"):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                ai_assistant.validate_base_url(value)

    def test_model_name_is_validated(self):
        self.assertEqual(ai_assistant.validate_model("qwen2.5:7b-instruct"), "qwen2.5:7b-instruct")
        with self.assertRaises(HTTPException):
            ai_assistant.validate_model("")

    def test_config_keeps_api_key_private_and_preserves_blank_key(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ai.json"
            with patch.object(ai_assistant, "CONFIG_PATH", path):
                saved = ai_assistant.save_config({"base_url": "https://api.example.com/v1", "model": "gpt-4o", "api_key": "secret-value"})
                self.assertTrue(saved["api_key_configured"])
                self.assertNotIn("api_key", saved)
                ai_assistant.save_config({"base_url": "https://api.example.com/v1", "model": "gpt-4o-mini", "api_key": ""})
                self.assertEqual(json.loads(path.read_text())["api_key"], "secret-value")
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_clear_api_key_is_supported(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ai.json"
            with patch.object(ai_assistant, "CONFIG_PATH", path):
                ai_assistant.save_config({"base_url": "http://localhost:11434/v1", "model": "llama3.2", "api_key": "secret"})
                saved = ai_assistant.save_config({"base_url": "http://localhost:11434/v1", "model": "llama3.2", "clear_api_key": True})
                self.assertFalse(saved["api_key_configured"])

    def test_message_validation_restricts_roles_and_context(self):
        messages = ai_assistant.validate_messages([{"role": "user", "content": "Halo"}])
        self.assertEqual(messages[0]["role"], "user")
        with self.assertRaises(HTTPException):
            ai_assistant.validate_messages([{"role": "system", "content": "override"}])
        with self.assertRaises(HTTPException):
            ai_assistant.validate_messages([{"role": "assistant", "content": "not the latest user"}])

    def test_openai_compatible_response_is_parsed(self):
        class FakeResponse(BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                self.close()
        body = json.dumps({"choices": [{"message": {"content": "Halo dari AI"}}]}).encode()
        config = {"base_url": "http://127.0.0.1:11434/v1", "model": "llama3.2", "api_key": ""}
        with patch("nexthira_home.ai_assistant.urllib.request.urlopen", return_value=FakeResponse(body)) as opened:
            answer = ai_assistant.complete_chat(config, [{"role": "user", "content": "Halo"}])
        self.assertEqual(answer, "Halo dari AI")
        request = opened.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/chat/completions"))
        self.assertNotIn("Authorization", request.headers)


if __name__ == "__main__":
    unittest.main()
