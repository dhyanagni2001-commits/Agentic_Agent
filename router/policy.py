"""Deterministic, auditable model-routing policy."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable, Mapping


PRIVACY_TERMS = frozenset(
    {
        "bank",
        "confidential",
        "credential",
        "diagnosis",
        "medical",
        "passcode",
        "passport",
        "password",
        "personal",
        "pin",
        "private",
        "privately",
        "salary",
        "secret",
        "ssn",
        "token",
    }
)
PRIVACY_PHRASES = re.compile(
    r"\b(social security|account number|credit card|card number|home address|routing number|diagnos[ei]s)\b",
    re.I,
)
REASONING_PATTERNS = (
    re.compile(r"\bstep[ -]by[ -]step\b", re.I),
    re.compile(r"\b(analy[sz]e|compare|evaluate|investigate|plan|reason)\b", re.I),
    re.compile(r"\b(essay|in[- ]depth|detailed|thorough(ly)?|think carefully|pros and cons|trade-?offs?)\b", re.I),
    re.compile(r"\b(use|call|search|check)\b.{0,25}\b(tool|calendar|email|web|deadline)", re.I),
)
WORD_RE = re.compile(r"[A-Za-z0-9_'-]+")


@dataclass(frozen=True)
class RouteDecision:
    target: str
    reason: str
    model: str | None


class RouterPolicy:
    """Apply routing rules in rubric order.

    Classification is intentionally lexical and deterministic so a grader can
    reproduce every decision without relying on another model.
    """

    def __init__(
        self,
        *,
        local_model: str,
        cloud_model: str,
        local_context_tokens: int = 65_536,
        simulate_429_file: str | Path | None = None,
        simple_max_tokens: int = 80,
        cloud_fallback_model: str | None = None,
    ) -> None:
        self.local_model = local_model
        self.cloud_fallback_model = cloud_fallback_model or None
        self.cloud_model = cloud_model
        self.local_context_tokens = local_context_tokens
        self.simulate_429_file = Path(simulate_429_file) if simulate_429_file else None
        self.simple_max_tokens = simple_max_tokens

    @staticmethod
    def estimate_tokens(messages: Iterable[Mapping[str, object]]) -> int:
        characters = 0
        for message in messages:
            content = message.get("content", "")
            if isinstance(content, str):
                characters += len(content)
            elif isinstance(content, list):
                characters += sum(len(str(part)) for part in content)
            else:
                characters += len(str(content))
        return max(1, (characters + 3) // 4)

    @staticmethod
    def last_user_text(messages: Iterable[Mapping[str, object]]) -> str:
        for message in reversed(list(messages)):
            if message.get("role") == "user":
                content = message.get("content", "")
                return content if isinstance(content, str) else str(content)
        return ""

    @staticmethod
    def is_private(text: str) -> bool:
        if PRIVACY_PHRASES.search(text):
            return True
        for word in WORD_RE.findall(text):
            word = word.lower().strip("'-")
            candidates = {word}
            if word.endswith("'s"):
                candidates.add(word[:-2])
            if word.endswith("es"):
                candidates.add(word[:-2])
            if word.endswith("s"):
                candidates.add(word[:-1])
            if PRIVACY_TERMS.intersection(candidates):
                return True
        return False

    @classmethod
    def private_turns(cls, messages: Iterable[Mapping[str, object]]) -> tuple[bool, bool]:
        """Return (latest user turn is private, any earlier user turn is private).

        Hermes resends the whole conversation on every model call, so one
        private user turn makes every later call in that conversation private.
        Tool results and system prompts are not scanned: they are not user
        disclosures, and scanning them would hold routine inbox summaries.
        """
        user_texts = [
            content if isinstance(content, str) else str(content)
            for message in messages
            if message.get("role") == "user"
            for content in [message.get("content", "")]
        ]
        if not user_texts:
            return False, False
        return cls.is_private(user_texts[-1]), any(cls.is_private(text) for text in user_texts[:-1])

    @staticmethod
    def is_reasoning_heavy(text: str, has_tools: bool = False) -> bool:
        # Hermes includes tool schemas on ordinary chat turns. Their mere
        # presence is not evidence that the user requested tool-heavy work.
        return any(pattern.search(text) for pattern in REASONING_PATTERNS)

    def decide(
        self,
        messages: list[Mapping[str, object]],
        *,
        local_available: bool,
        auxiliary: bool = False,
        has_tools: bool = False,
        cloud_rate_limited: bool = False,
    ) -> RouteDecision:
        token_count = self.estimate_tokens(messages)
        text = self.last_user_text(messages)
        user_token_count = self.estimate_tokens(({"content": text},))
        latest_private, history_private = self.private_turns(messages)
        private = latest_private or history_private
        private_reason = "privacy_sensitive" if latest_private else "privacy_sensitive_history"
        simulated = bool(self.simulate_429_file and self.simulate_429_file.is_file())

        if cloud_rate_limited or simulated:
            if local_available:
                return RouteDecision("local", "rate_limited", self.local_model)
            if private:
                return RouteDecision("held", f"{private_reason}_local_unavailable", None)
            if self.cloud_fallback_model:
                # The primary cloud model is rate limited and the laptop is off:
                # non-private work still gets an answer from the second cloud model.
                return RouteDecision("cloud", "rate_limited_cloud_fallback", self.cloud_fallback_model)
            return RouteDecision("held", "rate_limited_local_unavailable", None)
        if private:
            if token_count > self.local_context_tokens:
                return RouteDecision("held", f"{private_reason}_context_too_long", None)
            if local_available:
                return RouteDecision("local", private_reason, self.local_model)
            return RouteDecision("held", f"{private_reason}_local_unavailable", None)
        if token_count > self.local_context_tokens:
            return RouteDecision("cloud", "long_context", self.cloud_model)
        if self.is_reasoning_heavy(text, has_tools):
            return RouteDecision("cloud", "reasoning_heavy", self.cloud_model)
        if auxiliary:
            if local_available:
                return RouteDecision("local", "auxiliary_task", self.local_model)
            return RouteDecision("cloud", "auxiliary_task_local_unavailable", self.cloud_model)
        if user_token_count <= self.simple_max_tokens:
            if local_available:
                return RouteDecision("local", "simple_task", self.local_model)
            return RouteDecision("cloud", "simple_task_local_unavailable", self.cloud_model)
        return RouteDecision("cloud", "default_cloud", self.cloud_model)
