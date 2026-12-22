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


    def test_multiple_providers_and_default_route(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ai.json"
            with patch.object(ai_assistant, "CONFIG_PATH", path):
                ai_assistant.save_config({
                    "base_url": "https://api-one.example/v1",
                    "model": "model-one",
                    "api_key": "first-secret",
                })
                ai_assistant.save_provider({
                    "id": "secondary",
                    "name": "Secondary",
                    "base_url": "https://api-two.example/v1",
                    "model": "model-two",
                    "api_key": "second-secret",
                })
                self.assertEqual([item["id"] for item in ai_assistant.public_providers()], ["default", "secondary"])
                ai_assistant.set_default_provider("secondary")
                self.assertEqual(ai_assistant.public_config()["provider_id"], "secondary")
                self.assertEqual(ai_assistant._route_provider_ids("nexthira/default"), ["secondary", "default"])
                ai_assistant.delete_provider("default")
                self.assertEqual([item["id"] for item in ai_assistant.public_providers()], ["secondary"])

    def test_gateway_key_is_hashed_and_revocable(self):
        from starlette.requests import Request

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ai.json"
            with patch.object(ai_assistant, "CONFIG_PATH", path):
                created = ai_assistant.create_gateway_key("Nolthira Agent")
                stored = json.loads(path.read_text(encoding="utf-8"))
                self.assertNotIn(created["key"], path.read_text(encoding="utf-8"))
                self.assertEqual(stored["gateway_keys"][0]["hash"], __import__("hashlib").sha256(created["key"].encode()).hexdigest())
                request = Request({
                    "type": "http",
                    "method": "GET",
                    "path": "/v1/models",
                    "query_string": b"",
                    "headers": [(b"authorization", ("Bearer " + created["key"]).encode())],
                })
                ai_assistant._verify_gateway_key(request)
                ai_assistant.delete_gateway_key(created["id"])
                with self.assertRaises(HTTPException):
                    ai_assistant._verify_gateway_key(request)

    def test_ai_agent_prepares_install_only_until_approval(self):
        class PortProbe:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return False
            def bind(self, *_args):
                return None

        ai_assistant._PENDING_DEPLOYMENTS.clear()
        with patch.object(ai_assistant.app_store, "docker_runtime", return_value={"running": True, "architecture": "amd64"}), \
             patch.object(ai_assistant.app_store, "app_compatibility", return_value={"compatible": True, "reason": ""}), \
             patch.object(ai_assistant.app_store, "installed_apps", return_value=[]), \
             patch("nexthira_home.ai_assistant.socket.socket", return_value=PortProbe()):
            planned = ai_assistant._run_agent_tool("prepare_app_install", {"app_id": "uptime-kuma", "port": 32001})
        proposal = planned["proposal"]
        self.assertTrue(planned["approval_required"])
        self.assertEqual(proposal["app_id"], "uptime-kuma")
        self.assertEqual(proposal["port"], 32001)
        with patch.object(ai_assistant.app_store, "start_app_install", return_value={"id": "op123", "status": "running"}) as install:
            result = ai_assistant.approve_app_install(proposal["id"])
        self.assertEqual(result["id"], "op123")
        install.assert_called_once_with("uptime-kuma", {"port": 32001, "location": "system"})
        self.assertEqual(ai_assistant.pending_deployments(), [])

    def test_provider_dns_resolution_rejects_link_local_targets(self):
        answer = [(2, 1, 6, "", ("169.254.169.254", 443))]
        with patch("nexthira_home.ai_assistant.socket.getaddrinfo", return_value=answer):
            with self.assertRaises(ai_assistant.ProviderFailure):
                ai_assistant._validate_resolved_target({
                    "base_url": "https://provider.example/v1",
                    "model": "model",
                    "api_key": "",
                })


if __name__ == "__main__":
    unittest.main()
