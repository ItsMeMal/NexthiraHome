import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class AIAgentAttachmentUITests(unittest.TestCase):
    def test_ai_chat_has_file_picker_and_pending_attachments(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        for item in ("ai-chat-files", "ai-chat-attach", "ai-chat-pending-files"):
            self.assertIn('id="' + item + '"', html)
        self.assertIn('multiple accept=', html)
        self.assertIn(".zip", html)
        self.assertIn(".pdf", html)
        self.assertIn(".docx", html)
        self.assertIn(".xlsx", html)
        self.assertIn(".pptx", html)
        self.assertIn(".png", html)
        self.assertIn(".webp", html)

    def test_chat_upload_and_send_use_ai_file_routes(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('api("/api/ai/files"', js)
        self.assertIn('api("/api/ai/files/" + encodeURIComponent(id)', js)
        self.assertIn("async function uploadAIAttachment", js)
        self.assertIn("state.aiPendingAttachments", js)
        self.assertNotIn("8 * 1024 * 1024", js)
        self.assertNotIn("state.aiPendingAttachments.length >= 5", js)
        self.assertIn("attachments", js)
        self.assertIn("renderPendingAIAttachments", js)

    def test_uploaded_files_render_in_conversation_and_can_be_removed_before_send(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("(message.attachments || [])", js)
        self.assertIn("data-ai-pending-attachment-remove", js)
        self.assertIn('event.target.closest("[data-ai-pending-attachment-remove]")', js)


if __name__ == "__main__":
    unittest.main()
