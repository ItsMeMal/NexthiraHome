import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class AIAgentShellExecutionUITests(unittest.TestCase):
    def test_agent_workspace_explains_approval_and_service_permissions(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="ai-agent-shell-access"', html)
        self.assertIn("Approval required", html)
        self.assertIn("service berjalan sebagai root", html)

    def test_shell_preview_is_rendered_as_escaped_command_and_working_directory(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("state.aiShellCommands.map", js)
        self.assertIn("esc(item.command)", js)
        self.assertIn("esc(item.cwd)", js)
        self.assertIn("data-ai-shell-approve", js)
        self.assertIn("data-ai-shell-reject", js)

    def test_execution_and_pending_routes_are_wired_to_user_approval(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('api("/api/ai/agent/shell/pending")', js)
        self.assertIn('api("/api/ai/agent/shell/"+encodeURIComponent(item.id)+"/approve"', js)
        self.assertIn('api("/api/ai/agent/shell/"+encodeURIComponent(shellReject.dataset.aiShellReject)', js)
        listener = js.split('data-ai-shell-approve', 1)[-1]
        self.assertIn("dialogConfirm(", listener)
        self.assertIn("operation.stdout", js)

    def test_frontend_and_pwa_asset_versions_are_bumped(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        worker = (ROOT / "web" / "service-worker.js").read_text(encoding="utf-8")
        self.assertIn("app.js?v=20261230-ai-shell-1", html)
        self.assertIn("i18n.js?v=20261230-ai-shell-1", html)
        self.assertIn("nexthira-shell-v12", worker)
        self.assertIn("app.js?v=20261230-ai-shell-1", worker)


if __name__ == "__main__":
    unittest.main()
