"""End-of-day recap from the append-only journal."""

from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path


def compose(journal: str | Path, *, today: date | None = None) -> str:
    current = today or date.today()
    completed: list[str] = []
    waiting: list[str] = []
    try:
        lines = Path(journal).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    for line in lines[-1000:]:
        try:
            item = json.loads(line)
            timestamp = datetime.fromisoformat(str(item.get("timestamp", "")).replace("Z", "+00:00"))
        except (ValueError, TypeError, json.JSONDecodeError):
            continue
        if timestamp.date() != current:
            continue
        summary = str(item.get("summary", item.get("kind", "activity")))[:180]
        (waiting if item.get("waiting") else completed).append(summary)
    return "\n".join([
        f"End-of-day recap — {current.isoformat()}", "", "Completed:",
        *([f"• {item}" for item in completed[-12:]] or ["• No recorded activity"]),
        "", "Waiting for you:", *([f"• {item}" for item in waiting[-8:]] or ["• Nothing"]),
    ])[:4096]
