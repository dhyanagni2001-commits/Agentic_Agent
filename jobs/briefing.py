"""Morning briefing composer. This job reads data and sends Telegram only."""

from __future__ import annotations

from datetime import date
from typing import Iterable

from skills.calendar_skill import Event, events_on, free_gaps
from skills.deadline_tracker import Deadline
from skills.email_skill import MailSummary


def compose(events: Iterable[Event], emails: Iterable[MailSummary], deadlines: Iterable[Deadline], *, today: date | None = None, weather: str | None = None) -> str:
    current = today or date.today()
    day_events = events_on(events, current)
    lines = [f"Morning briefing — {current.isoformat()}", "", f"Weather: {weather or 'unavailable'}", "", "Calendar:"]
    lines.extend([f"• {event.start:%H:%M}–{event.end:%H:%M} {event.summary[:100]}" for event in day_events] or ["• No events"])
    gaps = free_gaps(day_events, current)
    lines.append("Free gaps: " + (", ".join(f"{start:%H:%M}–{end:%H:%M}" for start, end in gaps) or "none"))
    lines.append("\nUnread email:")
    lines.extend([f"• {'URGENT — ' if mail.urgent else ''}{mail.subject[:100]} ({mail.sender[:60]})" for mail in list(emails)[:5]] or ["• None"])
    lines.append("\nDeadlines:")
    deadline_lines = []
    for item in deadlines:
        remaining = item.days_remaining(current)
        if remaining >= 0:
            deadline_lines.append(f"• {item.name[:100]}: {remaining} day(s)")
    lines.extend(deadline_lines[:5] or ["• None"])
    return "\n".join(lines)[:4096]
