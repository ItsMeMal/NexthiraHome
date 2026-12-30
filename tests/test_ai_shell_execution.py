import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from nexthira_home import ai_assistant


class AIAgentShellExecutionTests(unittest.TestCase):
    def setUp(self):
        with ai_assistant._PENDING_SHELL_LOCK:
            ai_assistant._PENDING_SHELL_EXECUTIONS.clear()

    def tearDown(self):
        with ai_assistant._PENDING_SHELL_LOCK:
            ai_assistant._PENDING_SHELL_EXECUTIONS.clear()

    def test_shell_tool_is_available_to_the_ai_agent(self):
        tools = ai_assistant._agent_tool_definitions()
        shell = next(
            item["function"] for item in tools
            if item["function"]["name"] == "prepare_shell_execution"
        )
        self.assertIn("command", shell["parameters"]["required"])
        self.assertEqual(
            shell["parameters"]["properties"]["timeout_seconds"]["maximum"],
            ai_assistant.SHELL_MAX_TIMEOUT_SECONDS,
        )

    def test_shell_proposal_never_runs_before_dashboard_approval(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(ai_assistant.subprocess, "run") as run:
            result = ai_assistant._run_agent_tool(
                "prepare_shell_execution",
                {"command": "printf 'hello from host'", "cwd": temporary},
                write_authorized=True,
            )
            run.assert_not_called()
            self.assertTrue(result["approval_required"])
            self.assertEqual(result["shell_proposal"]["cwd"], str(Path(temporary).resolve()))
            self.assertEqual(result["shell_proposal"]["command"], "printf 'hello from host'")
            self.assertEqual(len(ai_assistant.pending_shell_executions()), 1)

    def test_shell_tool_rejects_implicit_write_without_user_request(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(ai_assistant, "prepare_shell_execution") as prepare:
            result = ai_assistant._run_agent_tool(
                "prepare_shell_execution",
                {"command": "id", "cwd": temporary},
                write_authorized=False,
            )
        self.assertFalse(result["ok"])
        prepare.assert_not_called()

    def test_shell_request_requires_an_action_but_not_a_magic_target_phrase(self):
        for message in (
            "Deploy this repository into /opt/apps/demo.",
            "Tolong jalankan npm install di /opt/apps/demo.",
            "Deploy.",
            "Run this script on the host.",
            "Could you deploy this project?",
            "Please execute the attached ZIP deployment.",
            "Gas.",
            "Lanjutkan.",
            "Do it.",
        ):
            with self.subTest(message=message):
                self.assertTrue(ai_assistant._explicit_agent_write_request(
                    [{"role": "user", "content": message}],
                    "prepare_shell_execution",
                ))

    def test_agent_prompt_requires_safe_non_destructive_deployment(self):
        self.assertIn("never use blanket rm -rf", ai_assistant.SYSTEM_PROMPT)
        self.assertIn("Do not run OS-wide upgrade", ai_assistant.SYSTEM_PROMPT)
        self.assertIn("Never ask the user to repeat a magic phrase", ai_assistant.SYSTEM_PROMPT)
        self.assertIn("do not provide a long manual paste-and-run script", ai_assistant.SYSTEM_PROMPT)

    def test_shell_request_questions_and_negative_requests_do_not_authorize_execution(self):
        for message in (
            "How do I deploy a repository?",
            "Should I deploy this project?",
            "Apakah perlu deploy aplikasi ini?",
            "Jangan jalankan command apa pun.",
            "I am thinking about deploying this later.",
            "I am planning to deploy this later.",
            "What happens if I deploy this?",
            "Do you know how to deploy this?",
        ):
            with self.subTest(message=message):
                self.assertFalse(ai_assistant._explicit_agent_write_request(
                    [{"role": "user", "content": message}],
                    "prepare_shell_execution",
                ))

    def test_prepare_shell_execution_validates_command_directory_and_timeout(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(HTTPException):
                ai_assistant.prepare_shell_execution("", temporary)
            with self.assertRaises(HTTPException):
                ai_assistant.prepare_shell_execution("pwd", "relative/path")
            with self.assertRaises(HTTPException):
                ai_assistant.prepare_shell_execution("pwd", str(Path(temporary) / "missing"))
            with self.assertRaises(HTTPException):
                ai_assistant.prepare_shell_execution("pwd", temporary, 9999)
            with self.assertRaises(HTTPException):
                ai_assistant.prepare_shell_execution("pwd", temporary, True)

    def test_approval_executes_exact_preview_in_selected_working_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            proposal = ai_assistant.prepare_shell_execution(
                "git status --short && npm install",
                temporary,
                240,
            )
            completed = subprocess.CompletedProcess(
                args=["/bin/bash", "-lc", "git status --short && npm install"],
                returncode=0,
                stdout="working tree clean\n",
                stderr="",
            )
            with patch.dict("os.environ", {"NEXTHIRA_TERMINAL_SHELL": ""}), \
                 patch.object(ai_assistant.shutil, "which", return_value="/bin/bash"), \
                 patch.object(ai_assistant.subprocess, "run", return_value=completed) as run:
                result = ai_assistant.approve_shell_execution(proposal["id"])
            self.assertTrue(result["ok"])
            self.assertEqual(result["exit_code"], 0)
            self.assertEqual(result["cwd"], str(Path(temporary).resolve()))
            self.assertEqual(result["command"], "git status --short && npm install")
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ["/bin/bash", "-lc", "git status --short && npm install"])
            self.assertEqual(run.call_args.kwargs["cwd"], str(Path(temporary).resolve()))
            self.assertEqual(run.call_args.kwargs["timeout"], 240)

    def test_approved_shell_proposal_cannot_be_replayed(self):
        with tempfile.TemporaryDirectory() as temporary:
            proposal = ai_assistant.prepare_shell_execution("true", temporary)
            completed = subprocess.CompletedProcess(args=["bash"], returncode=0, stdout="", stderr="")
            with patch.dict("os.environ", {"NEXTHIRA_TERMINAL_SHELL": ""}), \
                 patch.object(ai_assistant.shutil, "which", return_value="/bin/bash"), \
                 patch.object(ai_assistant.subprocess, "run", return_value=completed):
                ai_assistant.approve_shell_execution(proposal["id"])
                with self.assertRaises(HTTPException) as error:
                    ai_assistant.approve_shell_execution(proposal["id"])
            self.assertEqual(error.exception.status_code, 404)

    def test_shell_timeout_is_reported_with_partial_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            proposal = ai_assistant.prepare_shell_execution("sleep 20", temporary, 1)
            expired = subprocess.TimeoutExpired(
                cmd=["/bin/bash", "-lc", "sleep 20"],
                timeout=1,
                output=b"partial output",
                stderr=b"partial error",
            )
            with patch.dict("os.environ", {"NEXTHIRA_TERMINAL_SHELL": ""}), \
                 patch.object(ai_assistant.shutil, "which", return_value="/bin/bash"), \
                 patch.object(ai_assistant.subprocess, "run", side_effect=expired):
                result = ai_assistant.approve_shell_execution(proposal["id"])
        self.assertFalse(result["ok"])
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["exit_code"], 124)
        self.assertIn("partial output", result["stdout"])

    def test_shell_output_redacts_common_secret_formats(self):
        value = (
            "Authorization: Bearer bearer-secret "
            "password=hunter2 "
            "123456789:abcdefghijklmnopqrstuvwxyz012345 "
            "sk-abcdefghijklmnop"
        )
        redacted = ai_assistant._redact_shell_output(value)
        self.assertNotIn("bearer-secret", redacted)
        self.assertNotIn("hunter2", redacted)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz012345", redacted)
        self.assertNotIn("sk-abcdefghijklmnop", redacted)
        self.assertIn("[REDACTED]", redacted)


if __name__ == "__main__":
    unittest.main()
