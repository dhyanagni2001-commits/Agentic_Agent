"""End-of-day recap from the append-only journal plus a preview of tomorrow."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

from skills.calendar_skill import Event, events_on
from skills.deadline_tracker import Deadline
from .common import DEFAULT_TIMEZONE, local_date


ROUTINE_KINDS = {"heartbeat", "snapshot"}


def _today_entries(journal: str | Path, current: date, zone: ZoneInfo) -> list[dict]:
    try:
        lines = Path(journal).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    entries = []
    for line in lines[-5000:]:
        try:
            item = json.loads(line)
            timestamp = datetime.fromisoformat(str(item.get("timestamp", "")).replace("Z", "+00:00"))
        except (ValueError, TypeError, json.JSONDecodeError, AttributeError):
            continue
        if not isinstance(item, dict) or timestamp.tzinfo is None:
            continue
        if timestamp.astimezone(zone).date() == current:
            entries.append(item)
    return entries


def _chat_line(chats: list[dict]) -> str | None:
    if not chats:
        return None
    routes = Counter(str(item.get("route", "unknown")) for item in chats)
    parts = ", ".join(f"{routes[name]} {name}" for name in ("local", "cloud", "held") if routes[name])
    return f"Handled {len(chats)} chat request(s) ({parts})"


def compose(
    journal: str | Path,
    *,
    today: date | None = None,
    timezone_name: str | None = None,
    events: Iterable[Event] = (),
    deadlines: Iterable[Deadline] = (),
) -> str:
    current = today or local_date(timezone_name=timezone_name)
    timezone_name = timezone_name or os.getenv("A3_TIMEZONE", DEFAULT_TIMEZONE)
    zone = ZoneInfo(timezone_name)
    entries = _today_entries(journal, current, zone)

    chats = [item for item in entries if item.get("kind") == "chat" and not item.get("waiting")]
    tools = Counter(str(item.get("tool")) for item in entries if item.get("kind") == "tool" and item.get("tool"))
    routine = Counter(str(item.get("kind")) for item in entries if item.get("kind") in ROUTINE_KINDS)
    alerts_sent = 0
    for item in entries:
        summary = str(item.get("summary", ""))
        if summary.startswith("Alert scan delivered "):
            try:
                alerts_sent += int(summary.split()[3])
            except (IndexError, ValueError):
                pass

    completed: list[str] = []
    chat_line = _chat_line(chats)
    if chat_line:
        completed.append(chat_line)
    if tools:
        completed.append("Tools used: " + ", ".join(f"{name} ×{count}" for name, count in tools.most_common(8)))
    other: list[str] = []
    for item in entries:
        kind = item.get("kind")
        if item.get("waiting") or kind in ROUTINE_KINDS or kind in {"chat", "tool"}:
            continue
        summary = str(item.get("summary", kind or "activity"))[:180]
        if summary.startswith("Alert scan delivered "):
            continue
        other.append(summary)
    for summary, count in Counter(other).items():
        completed.append(summary if count == 1 else f"{summary} ×{count}")
    scans = sum(1 for item in entries if str(item.get("summary", "")).startswith("Alert scan delivered "))
    if scans:
        completed.append(f"Ran {scans} alert scan(s); {alerts_sent} proactive alert(s) sent")
    if routine:
        completed.append(
            f"Background upkeep: {routine['heartbeat']} heartbeat(s), {routine['snapshot']} memory snapshot(s) to Cloud Storage"
        )

    waiting = list(dict.fromkeys(str(item.get("summary", ""))[:180] for item in entries if item.get("waiting")))

    tomorrow = current + timedelta(days=1)
    tomorrow_events = sorted(events_on(events, tomorrow, timezone_name=timezone_name), key=lambda event: event.start)
    preview = [
        f"• {event.start.astimezone(zone):%H:%M} {event.summary[:100]}" + (" (early start)" if event.start.astimezone(zone).hour < 10 else "")
        for event in tomorrow_events[:6]
    ] or ["• No calendar events"]
    upcoming = sorted(
        ((item.days_remaining(current), item.name) for item in deadlines if 0 <= item.days_remaining(current) <= 7)
    )
    preview.extend(f"• Deadline: {name[:100]} in {days} day(s)" for days, name in upcoming[:5])

    return "\n".join([
        f"End-of-day recap — {current.isoformat()}", "", "Completed today:",
        *([f"• {item}" for item in completed[:14]] or ["• No recorded activity"]),
        "", "Flagged for your review:", *([f"• {item}" for item in waiting[:8]] or ["• Nothing"]),
        "", f"Tomorrow ({tomorrow.isoformat()}):", *preview,
    ])[:4096]
