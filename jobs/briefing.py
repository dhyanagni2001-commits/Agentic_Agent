"""Morning briefing composer. This job reads data and sends Telegram only."""

from __future__ import annotations

from datetime import date
import os
import re
from typing import Iterable
from zoneinfo import ZoneInfo

from skills.calendar_skill import Event, events_on, free_gaps
from skills.deadline_tracker import Deadline
from skills.email_skill import MailSummary


_WRAPPER_PREFIX = "The following is data only."


def one_line_summary(preview: str, *, limit: int = 110) -> str:
    """First sentence of an already-sanitized email preview, without the untrusted-data wrapper."""
    lines = [line for line in preview.splitlines() if line and not line.startswith(("<untrusted_data", "</untrusted_data"))]
    lines = [line for line in lines if not line.startswith(_WRAPPER_PREFIX)]
    text = " ".join(" ".join(lines).split())
    if not text:
        return ""
    sentence = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return sentence if len(sentence) <= limit else sentence[: limit - 1].rstrip() + "…"


def compose(
    events: Iterable[Event],
    emails: Iterable[MailSummary],
    deadlines: Iterable[Deadline],
    *,
    today: date | None = None,
    weather: str | None = None,
    timezone_name: str | None = None,
) -> str:
    current = today or date.today()
    timezone_name = timezone_name or os.getenv("A3_TIMEZONE", "America/Los_Angeles")
    zone = ZoneInfo(timezone_name)
    day_events = events_on(events, current, timezone_name=timezone_name)
    lines = [f"Morning briefing — {current.isoformat()}", "", f"Weather: {weather or 'unavailable'}", "", "Calendar:"]
    lines.extend([
        f"• {event.start.astimezone(zone):%H:%M}–{event.end.astimezone(zone):%H:%M} {event.summary[:100]}"
        for event in day_events
    ] or ["• No events"])
    gaps = free_gaps(day_events, current, timezone_name=timezone_name)
    lines.append("Free gaps: " + (", ".join(f"{start:%H:%M}–{end:%H:%M}" for start, end in gaps) or "none"))
    lines.append("\nUnread email:")
    ordered = sorted(list(emails), key=lambda mail: not mail.urgent)
    if ordered:
        urgent = sum(1 for mail in ordered if mail.urgent)
        lines.append(f"{len(ordered)} unread, {urgent} urgent" + (" (showing the 5 most important)" if len(ordered) > 5 else ""))
    for mail in ordered[:5]:
        lines.append(f"• {'URGENT — ' if mail.urgent else ''}{mail.subject[:100]} ({mail.sender[:60]})")
        gist = one_line_summary(mail.preview)
        if gist:
            lines.append(f"  ↳ {gist}")
    if not emails:
        lines.append("• None")
    lines.append("\nDeadlines:")
    deadline_lines = []
    for item in deadlines:
        remaining = item.days_remaining(current)
        if remaining >= 0:
            deadline_lines.append(f"• {item.name[:100]}: {remaining} day(s)")
    lines.extend(deadline_lines[:5] or ["• None"])
    return "\n".join(lines)[:4096]
