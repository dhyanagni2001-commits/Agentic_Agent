"""Content-free activity journal entries for the end-of-day recap.

The router sees every model call, so it is the one place that knows which
chat turns were handled, where they ran, which tools they used, and which
private requests were held. Entries contain only route metadata and tool
names, never prompt or response text. A turn is identified by a hash of its
latest user message that lives only in memory, so the many model calls one
Hermes turn makes (tool loops, title generation) produce one journal entry.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
import threading
import time
from typing import Any, Callable, Iterable, Mapping

from memory.state import append_journal


LOGGER = logging.getLogger("a3.activity")
ROUTE_LABELS = {"local": "local Gemma", "cloud": "cloud NIM", "held": "held (not sent to any model)"}


def _tool_names_since_last_user(messages: Iterable[Mapping[str, Any]]) -> list[str]:
    names: list[str] = []
    for message in reversed(list(messages)):
        if message.get("role") == "user":
            break
        for call in message.get("tool_calls") or []:
            if isinstance(call, Mapping):
                function = call.get("function")
                name = function.get("name") if isinstance(function, Mapping) else None
                if isinstance(name, str) and name:
                    names.append(name[:64])
    return names


class ActivityJournal:
    def __init__(
        self,
        path: str | Path,
        *,
        ttl_seconds: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
        writer: Callable[[Path, dict[str, Any]], None] = append_journal,
    ) -> None:
        self.path = Path(path)
        self.ttl_seconds = ttl_seconds
        self.clock = clock
        self.writer = writer
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()

    def _first_time(self, key: str) -> bool:
        now = self.clock()
        with self._lock:
            for stale in [item for item, seen in self._seen.items() if now - seen > self.ttl_seconds]:
                del self._seen[stale]
            if key in self._seen:
                return False
            self._seen[key] = now
            return True

    def _write(self, event: dict[str, Any]) -> None:
        try:
            self.writer(self.path, event)
        except OSError as exc:  # never let bookkeeping break a chat turn
            LOGGER.warning("activity journal write failed: %s", type(exc).__name__)

    def record(self, messages: list[Mapping[str, Any]], *, target: str, reason: str, user_text: str) -> None:
        turn = hashlib.sha256(user_text.encode("utf-8", "replace")).hexdigest()
        if self._first_time(f"turn:{turn}"):
            label = ROUTE_LABELS.get(target, target)
            if target == "held":
                self._write({
                    "kind": "chat",
                    "route": target,
                    "reason": reason,
                    "waiting": True,
                    "summary": "A private request was held because local Gemma was offline; resend it when the laptop is online",
                })
            else:
                self._write({
                    "kind": "chat",
                    "route": target,
                    "reason": reason,
                    "summary": f"Answered a chat request via {label} ({reason})",
                })
        for tool in _tool_names_since_last_user(messages):
            if self._first_time(f"tool:{turn}:{tool}"):
                self._write({"kind": "tool", "tool": tool, "summary": f"Used tool {tool}"})
