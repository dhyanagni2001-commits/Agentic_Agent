from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plugins.a3 import _memory_recall, register
from plugins.a3.security import ApprovalStore, EmailSendPolicy
import plugins.a3.hooks as hooks


class FakeContext:
    def __init__(self):
        self.hooks = []
        self.tools = []

    def register_hook(self, name, handler):
        self.hooks.append((name, handler))

    def register_tool(self, **definition):
        self.tools.append(definition)


class PluginRegistrationTests(unittest.TestCase):
    def test_registers_exact_expected_surface(self):
        context = FakeContext()
        register(context)
        self.assertEqual([name for name, _ in context.hooks], ["pre_tool_call"])
        names = [tool["name"] for tool in context.tools]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), {
            "a3_calendar",
            "a3_email_unread",
            "a3_email_draft",
            "a3_web_search",
            "a3_memory_recall",
            "deadline_tracker",
            "send_email",
        })
        for tool in context.tools:
            self.assertTrue(callable(tool["handler"]))
            self.assertEqual(tool["schema"]["name"], tool["name"])
            self.assertEqual(tool["schema"]["parameters"]["type"], "object")

    def test_send_tool_declares_every_runtime_secret_dependency(self):
        context = FakeContext()
        register(context)
        send_tool = next(tool for tool in context.tools if tool["name"] == "send_email")
        self.assertEqual(
            set(send_tool["requires_env"]),
            {"A3_EMAIL_RECIPIENT_ALLOWLIST", "IMAP_USERNAME", "IMAP_PASSWORD"},
        )

    def test_missing_platform_fails_closed_for_send(self):
        with tempfile.TemporaryDirectory() as directory:
            policy = EmailSendPolicy(ApprovalStore(Path(directory) / "approvals.db"), ["allowed@example.com"])
            with patch.object(hooks, "_POLICY", policy), patch.dict("os.environ", {"HERMES_SESSION_PLATFORM": ""}):
                result = hooks.on_pre_tool_call(
                    "send_email",
                    {"to": "allowed@example.com", "subject": "Test", "body": "Body"},
                )
        self.assertEqual(result["action"], "block")

    def test_non_send_tool_passes_through_hook(self):
        self.assertIsNone(hooks.on_pre_tool_call("a3_calendar", {"date": "2026-11-12"}, platform="api_server"))

    def test_memory_recall_reads_only_fixed_profile_files(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / "memory").mkdir()
            (home / "USER.md").write_text("- Project: Project Cardinal\n", encoding="utf-8")
            (home / "memory" / "CONTEXT.md").write_text("- Color: orange\n", encoding="utf-8")
            with patch.dict("os.environ", {"HERMES_HOME": directory}):
                result = _memory_recall({"topic": "project"})
        self.assertIn("Project Cardinal", result)
        self.assertNotIn("orange", result)


if __name__ == "__main__":
    unittest.main()
