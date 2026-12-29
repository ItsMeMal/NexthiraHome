import time
import unittest
from unittest.mock import patch

from nexthira_home import ai_assistant


class AIAgentToolTests(unittest.TestCase):
    def test_agent_memory_and_skill_writes_require_explicit_user_intent(self):
        no_request = [{"role": "user", "content": "My server runs Armbian."}]
        self.assertFalse(ai_assistant._explicit_agent_write_request(no_request, "remember_fact"))
        self.assertTrue(ai_assistant._explicit_agent_write_request(
            [{"role": "user", "content": "Please remember that my server runs Armbian."}],
            "remember_fact",
        ))
        self.assertFalse(ai_assistant._explicit_agent_write_request(
            [{"role": "user", "content": "Do not remember this."}],
            "remember_fact",
        ))
        self.assertTrue(ai_assistant._explicit_agent_write_request(
            [{"role": "user", "content": "Forget that saved memory."}],
            "forget_memory",
        ))
        self.assertTrue(ai_assistant._explicit_agent_write_request(
            [{"role": "user", "content": "Buat skill baru untuk pemeriksaan host."}],
            "save_agent_skill",
        ))
        self.assertFalse(ai_assistant._explicit_agent_write_request(
            [{"role": "user", "content": "Jangan buat skill baru."}],
            "save_agent_skill",
        ))

    def test_memory_write_tool_is_blocked_without_user_permission(self):
        with patch.object(ai_assistant.agent_runtime, "remember_fact") as remember:
            result = ai_assistant._run_agent_tool("remember_fact", {"content": "server runs Armbian"})
        self.assertFalse(result["ok"])
        remember.assert_not_called()

    def test_agent_tools_include_memory_skills_and_read_only_host_actions(self):
        names = {
            item["function"]["name"]
            for item in ai_assistant._agent_tool_definitions()
        }
        self.assertTrue({
            "remember_fact", "search_memories", "forget_memory",
            "list_agent_skills", "read_agent_skill", "save_agent_skill",
            "get_host_status", "list_managed_services", "list_installed_apps",
            "list_available_apps", "prepare_app_install",
        }.issubset(names))

    def test_get_host_status_reads_existing_monitoring_history(self):
        sample = {"ts": 123.0, "cpu": 22.5, "memory": 41.0, "disk": 50.0, "temperature": None}
        history = {
            "samples": [sample],
            "thresholds": {"cpu": 90.0},
            "alerts": [
                {"id": 4, "metric": "cpu", "value": 95.0, "threshold": 90.0, "ts": 100.0, "resolved_at": None},
                {"id": 5, "metric": "disk", "value": 98.0, "threshold": 95.0, "ts": 90.0, "resolved_at": 110.0},
            ],
        }
        with patch.object(ai_assistant.monitoring, "read_monitoring", return_value=history), \
             patch.object(ai_assistant.monitoring.psutil, "boot_time", return_value=time.time() - 3600), \
             patch.object(ai_assistant.socket, "gethostname", return_value="homelab"):
            result = ai_assistant._run_agent_tool("get_host_status", {})
        self.assertEqual(result["host"], "homelab")
        self.assertEqual(result["metrics"], sample)
        self.assertEqual(result["thresholds"]["cpu"], 90.0)
        self.assertEqual([item["id"] for item in result["active_alerts"]], [4])
        self.assertGreaterEqual(result["uptime_seconds"], 3599)

    def test_service_listing_respects_android_capability_boundary(self):
        with patch.object(ai_assistant.os_compat, "detect_environment", return_value={
            "capabilities": {"service_management": {
                "supported": False, "reason": "Termux cannot manage Android host services."
            }}
        }), patch.object(ai_assistant.os_compat, "list_services") as list_services:
            result = ai_assistant._run_agent_tool("list_managed_services", {})
        self.assertFalse(result["available"])
        self.assertIn("Termux", result["reason"])
        list_services.assert_not_called()

    def test_installed_app_list_is_read_only(self):
        with patch.object(ai_assistant.app_store, "installed_apps", return_value=[
            {"id": "jellyfin", "name": "Jellyfin", "state": "running"}
        ]) as installed:
            result = ai_assistant._run_agent_tool("list_installed_apps", {})
        installed.assert_called_once_with()
        self.assertEqual(result["apps"][0]["id"], "jellyfin")


if __name__ == "__main__":
    unittest.main()
