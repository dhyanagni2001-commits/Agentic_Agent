"""Proactive alert rules with stable deduplication keys."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from typing import Iterable

from skills.calendar_skill import Event
from skills.deadline_tracker import Deadline, repository_dirty
from skills.email_skill import MailSummary


def collect(events: Iterable[Event], emails: Iterable[MailSummary], deadlines: Iterable[Deadline], *, now: datetime | None = None) -> list[tuple[str, str, int]]:
    current = now or datetime.now(timezone.utc)
    found: list[tuple[str, str, int]] = []
    for event in events:
        minutes = (event.start - current).total_seconds() / 60
        if 20 <= minutes <= 40:
            key = f"meeting:{event.uid or event.start.isoformat()}"
            found.append((key, f"Meeting in {round(minutes)} minutes: {event.summary[:150]}", 12 * 3600))
    for deadline in deadlines:
        remaining = deadline.days_remaining(current.date())
        if 0 <= remaining <= 3:
            dirty = repository_dirty(deadline.repository)
            suffix = "; repository has uncommitted changes" if dirty else ""
            found.append((f"deadline:{deadline.name}:{deadline.due}", f"Deadline in {remaining} day(s): {deadline.name[:150]}{suffix}", 24 * 3600))
    for message in emails:
        if message.urgent:
            digest = hashlib.sha256((message.message_id or message.subject).encode()).hexdigest()[:16]
            found.append((f"mail:{digest}", f"Time-sensitive unread email: {message.subject[:150]}", 24 * 3600))
    return found
