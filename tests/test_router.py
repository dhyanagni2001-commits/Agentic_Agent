from pathlib import Path
import tempfile
import unittest

from router.policy import RouterPolicy


class RouterPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.flag = Path(self.temporary.name) / "SIMULATE_429"
        self.policy = RouterPolicy(local_model="gemma", cloud_model="nim", local_context_tokens=100,
                                   simulate_429_file=self.flag, simple_max_tokens=20)

    def tearDown(self):
        self.temporary.cleanup()

    @staticmethod
    def messages(text):
        return [{"role": "user", "content": text}]

    def assert_route(self, text, target, reason, **kwargs):
        decision = self.policy.decide(self.messages(text), local_available=kwargs.pop("local_available", True), **kwargs)
        self.assertEqual((decision.target, decision.reason), (target, reason))

    def test_simulated_rate_limit_routes_local(self):
        self.flag.touch()
        self.assert_route("analyze this", "local", "rate_limited")

    def test_rate_limit_holds_when_local_offline(self):
        self.flag.touch()
        self.assert_route("hello", "held", "rate_limited_local_unavailable", local_available=False)

    def test_long_context_routes_cloud(self):
        self.assert_route("x" * 405, "cloud", "long_context")

    def test_private_long_context_is_never_sent_to_cloud(self):
        self.assert_route("private " + "x" * 405, "held", "privacy_sensitive_context_too_long")

    def test_private_routes_local(self):
        self.assert_route("This is confidential", "local", "privacy_sensitive")

    def test_private_is_held_when_local_offline(self):
        self.assert_route("my PASSWORD is fake", "held", "privacy_sensitive_local_unavailable", local_available=False)

    def test_reasoning_routes_cloud(self):
        self.assert_route("Explain step by step", "cloud", "reasoning_heavy")

    def test_tool_schemas_do_not_make_simple_chat_complex(self):
        self.assert_route("hello", "local", "simple_task", has_tools=True)

    def test_explicit_tool_request_routes_cloud(self):
        self.assert_route("Use the calendar tool to plan my day", "cloud", "reasoning_heavy", has_tools=True)

    def test_hermes_system_prompt_does_not_override_simple_user_request(self):
        messages = [
            {"role": "system", "content": "x" * 300},
            {"role": "user", "content": "What is 12 times 9?"},
        ]
        decision = self.policy.decide(messages, local_available=True, has_tools=True)
        self.assertEqual((decision.target, decision.reason), ("local", "simple_task"))

    def test_simple_routes_local(self):
        self.assert_route("What is 12 times 9?", "local", "simple_task")

    def test_simple_falls_back_to_cloud(self):
        self.assert_route("hello", "cloud", "simple_task_local_unavailable", local_available=False)

    def test_auxiliary_routes_local(self):
        self.assert_route("title", "local", "auxiliary_task", auxiliary=True)

    def test_auxiliary_falls_back_to_cloud(self):
        self.assert_route("title", "cloud", "auxiliary_task_local_unavailable", auxiliary=True, local_available=False)

    def test_default_routes_cloud(self):
        self.assert_route("word " * 30, "cloud", "default_cloud")

    def test_privacy_matches_whole_words_only(self):
        self.assertFalse(self.policy.is_private("tokenize this public text"))

    def test_privacy_is_case_insensitive_and_handles_punctuation(self):
        self.assertTrue(self.policy.is_private("My SeCrEt, must stay here."))

    def test_earlier_private_user_turn_keeps_whole_conversation_private(self):
        messages = [
            {"role": "user", "content": "This is confidential: locker code 4471"},
            {"role": "assistant", "content": "acknowledged"},
            {"role": "user", "content": "Compare cats and dogs"},
        ]
        decision = self.policy.decide(messages, local_available=True)
        self.assertEqual((decision.target, decision.reason), ("local", "privacy_sensitive_history"))
        offline = self.policy.decide(messages, local_available=False)
        self.assertEqual((offline.target, offline.reason), ("held", "privacy_sensitive_history_local_unavailable"))

    def test_private_words_in_system_or_tool_messages_do_not_mark_request_private(self):
        messages = [
            {"role": "system", "content": "Never reveal private credentials or passwords."},
            {"role": "user", "content": "Summarize my unread emails"},
            {"role": "tool", "content": "Google security alert: your password was changed"},
        ]
        decision = self.policy.decide(messages, local_available=False)
        self.assertEqual(decision.target, "cloud")

    def test_plural_and_phrase_privacy_terms_are_detected(self):
        for text in ("my passwords are on a sticky note", "keep my secrets", "my credentials",
                     "my PIN is 1234", "my social security number", "my salary"):
            with self.subTest(text=text):
                self.assert_route(text, "held", "privacy_sensitive_local_unavailable", local_available=False)

    def test_long_form_writing_routes_cloud(self):
        self.assert_route("Write a detailed essay", "cloud", "reasoning_heavy")

    def test_token_estimation_supports_multimodal_content(self):
        messages = [{"role": "user", "content": [{"type": "text", "text": "hello"}]}]
        self.assertGreater(self.policy.estimate_tokens(messages), 0)


if __name__ == "__main__":
    unittest.main()
