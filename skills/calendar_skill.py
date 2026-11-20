"""Read-only iCalendar skill with conflict and free-gap detection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import os
from pathlib import Path
import re
import tempfile
import time as time_module
from typing import Iterable
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .security import sanitize_untrusted


@dataclass(frozen=True)
class Event:
    uid: str
    summary: str
    start: datetime
    end: datetime
    description: str = ""


def _unfold(ical: str) -> list[str]:
    unfolded: list[str] = []
    for raw in ical.replace("\r\n", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += raw[1:]
        else:
            unfolded.append(raw)
    return unfolded


def _parse_datetime(value: str, tzid: str | None = None) -> datetime:
    value = value.strip()
    if re.fullmatch(r"\d{8}", value):
        parsed = datetime.strptime(value, "%Y%m%d")
        return parsed.replace(tzinfo=timezone.utc)
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    zone = timezone.utc
    if tzid:
        try:
            zone = ZoneInfo(tzid)
        except ZoneInfoNotFoundError:
            zone = timezone.utc
    return datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=zone)


def parse_ical(ical: str) -> list[Event]:
    events: list[Event] = []
    current: dict[str, str] | None = None
    for line in _unfold(ical):
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            if "DTSTART" in current:
                try:
                    start = _parse_datetime(current["DTSTART"], current.get("DTSTART_TZID"))
                    if "DTEND" in current:
                        end = _parse_datetime(current["DTEND"], current.get("DTEND_TZID", current.get("DTSTART_TZID")))
                    else:
                        end = start + (timedelta(days=1) if re.fullmatch(r"\d{8}", current["DTSTART"].strip()) else timedelta(hours=1))
                    if end <= start:
                        end = start + timedelta(hours=1)
                    events.append(Event(current.get("UID", ""), current.get("SUMMARY", "(untitled)"), start, end,
                                        current.get("DESCRIPTION", "")))
                except ValueError:
                    pass
            current = None
        elif current is not None and ":" in line:
            raw_key, value = line.split(":", 1)
            parts = raw_key.split(";")
            key = parts[0]
            current[key] = value.replace("\\n", "\n").replace("\\,", ",")
            for parameter in parts[1:]:
                if parameter.startswith("TZID="):
                    current[f"{key}_TZID"] = parameter.split("=", 1)[1]
    return sorted(events, key=lambda event: event.start)


MAX_ICAL_BYTES = 2_000_000


def _download_ical(url: str, timeout: float) -> bytes:
    if not url.startswith("https://"):
        raise ValueError("calendar URL must use HTTPS")
    request = Request(url, headers={"User-Agent": "CSCI599-A3/1.0"})
    with urlopen(request, timeout=timeout) as response:
        if int(response.headers.get("Content-Length", "0") or 0) > MAX_ICAL_BYTES:
            raise ValueError("calendar response too large")
        payload = response.read(MAX_ICAL_BYTES + 1)
    if len(payload) > MAX_ICAL_BYTES:
        raise ValueError("calendar response too large")
    return payload


def fetch_ical(url: str, *, timeout: float = 10) -> list[Event]:
    return parse_ical(_download_ical(url, timeout).decode("utf-8", errors="replace"))


def fetch_ical_cached(
    url: str,
    cache_path: str | Path,
    *,
    timeout: float = 10,
    max_stale_seconds: float = 24 * 60 * 60,
) -> list[Event]:
    if not url.startswith("https://"):
        raise ValueError("calendar URL must use HTTPS")
    cache = Path(cache_path)
    try:
        payload = _download_ical(url, timeout)
    except (OSError, TimeoutError):
        if not cache.is_file() or time_module.time() - cache.stat().st_mtime > max_stale_seconds:
            raise
        payload = cache.read_bytes()
        if len(payload) > MAX_ICAL_BYTES:
            raise ValueError("cached calendar response too large")
        return parse_ical(payload.decode("utf-8", errors="replace"))
    cache.parent.mkdir(parents=True, exist_ok=True)
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=cache.parent, prefix=f".{cache.name}.", delete=False) as temporary:
            temporary.write(payload)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary_name = temporary.name
        os.replace(temporary_name, cache)
    finally:
        if temporary_name:
            Path(temporary_name).unlink(missing_ok=True)
    return parse_ical(payload.decode("utf-8", errors="replace"))


def events_on(events: Iterable[Event], day: date, *, timezone_name: str | None = None) -> list[Event]:
    selected = []
    requested_zone = ZoneInfo(timezone_name) if timezone_name else None
    for event in events:
        zone = requested_zone or event.start.tzinfo or timezone.utc
        day_start = datetime.combine(day, time.min, tzinfo=zone)
        day_end = day_start + timedelta(days=1)
        if event.start < day_end and event.end > day_start:
            selected.append(event)
    return sorted(selected, key=lambda event: event.start)


def conflicts(events: Iterable[Event]) -> list[tuple[Event, Event]]:
    ordered = sorted(events, key=lambda event: event.start)
    found: list[tuple[Event, Event]] = []
    for index, event in enumerate(ordered):
        for other in ordered[index + 1:]:
            if other.start >= event.end:
                break
            if other.end > event.start:
                found.append((event, other))
    return found


def free_gaps(
    events: Iterable[Event],
    day: date,
    *,
    start_hour: int = 8,
    end_hour: int = 18,
    timezone_name: str | None = None,
) -> list[tuple[datetime, datetime]]:
    event_list = list(events)
    zone = ZoneInfo(timezone_name) if timezone_name else (event_list[0].start.tzinfo if event_list else timezone.utc)
    cursor = datetime.combine(day, time(start_hour), tzinfo=zone)
    end_of_day = datetime.combine(day, time(end_hour), tzinfo=zone)
    gaps: list[tuple[datetime, datetime]] = []
    for event in events_on(event_list, day, timezone_name=timezone_name):
        if event.end <= cursor or event.start >= end_of_day:
            continue
        clipped_start = max(event.start, cursor).astimezone(zone)
        if clipped_start > cursor:
            gaps.append((cursor, clipped_start))
        cursor = max(cursor, min(event.end, end_of_day)).astimezone(zone)
    if cursor < end_of_day:
        gaps.append((cursor, end_of_day))
    return gaps


def safe_event_text(event: Event) -> str:
    return sanitize_untrusted("calendar", f"{event.summary}\n{event.description}")
