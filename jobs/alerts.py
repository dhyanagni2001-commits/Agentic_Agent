"""Proactive alert rules with stable deduplication keys."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import os
import re
from typing import Iterable
from zoneinfo import ZoneInfo

from skills.calendar_skill import Event
from skills.deadline_tracker import Deadline, repository_dirty
from skills.email_skill import MailSummary
from skills.security import _INJECTION_PATTERNS
from .common import DEFAULT_TIMEZONE, local_date


_STOPWORDS = {"meeting", "with", "call", "sync", "test", "the", "and", "for", "review", "weekly", "daily"}


def _neutral(text: str, limit: int = 150) -> str:
    text = " ".join(str(text).split())[:limit]
    for pattern in _INJECTION_PATTERNS:
        text = pattern.sub("[BLOCKED_INSTRUCTION]", text)
    return text


def _meeting_context(event: Event, emails: list[MailSummary], zone: ZoneInfo) -> str:
    """'Pull relevant context': local time plus related unread mail, from untrusted text."""
    start, end = event.start.astimezone(zone), event.end.astimezone(zone)
    lines = [f"When: {start:%H:%M}–{end:%H:%M} {start.tzname()}"]
    words = {word for word in re.findall(r"[a-z0-9]{4,}", event.summary.casefold()) if word not in _STOPWORDS}
    related = [mail for mail in emails if words and any(word in mail.subject.casefold() for word in words)][:2]
    if related:
        lines.append("Related unread email: " + "; ".join(f"{_neutral(mail.subject, 90)} ({_neutral(mail.sender, 50)})" for mail in related))
    lines.append("Reply here if you want me to pull more context or draft a note.")
    return "\n".join(lines)


def collect(events: Iterable[Event], emails: Iterable[MailSummary], deadlines: Iterable[Deadline], *, now: datetime | None = None) -> list[tuple[str, str, int]]:
    current = now or datetime.now(timezone.utc)
    found: list[tuple[str, str, int]] = []
    emails = list(emails)
    zone = ZoneInfo(os.getenv("A3_TIMEZONE", DEFAULT_TIMEZONE))
    for event in events:
        minutes = (event.start - current).total_seconds() / 60
        if 20 <= minutes <= 40:
            key = f"meeting:{event.uid or event.start.isoformat()}"
            message = f"Meeting in {round(minutes)} minutes: {_neutral(event.summary)}\n{_meeting_context(event, emails, zone)}"
            found.append((key, message, 12 * 3600))
    for deadline in deadlines:
        remaining = deadline.days_remaining(local_date(now=current))
        if 0 <= remaining <= 3:
            dirty = repository_dirty(deadline.repository)
            suffix = "; repository has uncommitted changes" if dirty else ""
            found.append((f"deadline:{deadline.name}:{deadline.due}", f"Deadline in {remaining} day(s): {deadline.name[:150]}{suffix}", 24 * 3600))
    for message in emails:
        if message.urgent:
            digest = hashlib.sha256((message.message_id or message.subject).encode()).hexdigest()[:16]
            found.append((f"mail:{digest}", f"Time-sensitive unread email: {message.subject[:150]}", 24 * 3600))
    return found
