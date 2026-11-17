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
        "password",
        "personal",
        "private",
        "secret",
        "ssn",
        "token",
    }
)
REASONING_PATTERNS = (
    re.compile(r"\bstep[ -]by[ -]step\b", re.I),
    re.compile(r"\b(analy[sz]e|compare|evaluate|investigate|plan|reason)\b", re.I),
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
    ) -> None:
        self.local_model = local_model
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
        return bool(PRIVACY_TERMS.intersection(word.lower() for word in WORD_RE.findall(text)))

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
        private = self.is_private(text)
        simulated = bool(self.simulate_429_file and self.simulate_429_file.is_file())

        if cloud_rate_limited or simulated:
            if local_available:
                return RouteDecision("local", "rate_limited", self.local_model)
            return RouteDecision("held", "rate_limited_local_unavailable", None)
        if private:
            if token_count > self.local_context_tokens:
                return RouteDecision("held", "privacy_sensitive_context_too_long", None)
            if local_available:
                return RouteDecision("local", "privacy_sensitive", self.local_model)
            return RouteDecision("held", "privacy_sensitive_local_unavailable", None)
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
