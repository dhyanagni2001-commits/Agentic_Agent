"""Thread-safe local-provider health state."""

from __future__ import annotations

from dataclasses import dataclass
import threading
import time


@dataclass(frozen=True)
class HealthSnapshot:
    available: bool
    checked_at: float
    detail: str


class LocalHealth:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snapshot = HealthSnapshot(False, 0.0, "not_checked")

    def update(self, available: bool, detail: str) -> tuple[HealthSnapshot, bool]:
        with self._lock:
            changed = available != self._snapshot.available
            self._snapshot = HealthSnapshot(available, time.time(), detail[:120])
            return self._snapshot, changed

    def get(self) -> HealthSnapshot:
        with self._lock:
            return self._snapshot
