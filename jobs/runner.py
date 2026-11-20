"""CLI entry point intended for cron or Cloud Scheduler."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import imaplib
import json
import os
from pathlib import Path
import sys

from memory.state import append_journal, create_snapshot
from skills.calendar_skill import fetch_ical_cached
from skills.deadline_tracker import parse_deadlines
from skills.email_skill import ImapReader, deliver_alert_copy
from skills.weather import PROVIDER as WEATHER_PROVIDER, current_weather
from .alerts import collect
from .briefing import compose as compose_briefing
from .common import Deduplicator, local_date, send_telegram
from .recap import compose as compose_recap


HOME = Path(os.getenv("HERMES_HOME", "/var/lib/hermes"))


def emit_job(job: str, *, succeeded: bool = True, delivered: int | None = None, **details: object) -> None:
    record = {
        "kind": "job_result",
        "job": job,
        "succeeded": succeeded,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if delivered is not None:
        record["delivered"] = delivered
    record.update(details)
    print(json.dumps(record, separators=(",", ":")), flush=True)


def load_sources(*, include_email: bool = True):
    source_errors: list[str] = []
    events = []
    if os.getenv("CALENDAR_ICS_URL"):
        try:
            events = fetch_ical_cached(os.environ["CALENDAR_ICS_URL"], HOME / "calendar-cache.ics")
        except OSError:
            source_errors.append("calendar")
    emails = []
    if include_email and os.getenv("IMAP_HOST"):
        try:
            emails = ImapReader(
                os.environ["IMAP_HOST"], os.environ["IMAP_USERNAME"], os.environ["IMAP_PASSWORD"]
            ).unread(limit=50)
        except (OSError, imaplib.IMAP4.error):
            source_errors.append("email")
    deadlines_path = Path(os.getenv("A3_DEADLINES_FILE", HOME / "deadlines.md"))
    deadlines = parse_deadlines(deadlines_path.read_text(encoding="utf-8"), base=deadlines_path.parent) if deadlines_path.exists() else []
    return events, emails, deadlines, source_errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("job", choices=("briefing", "alerts", "recap", "snapshot", "heartbeat"))
    args = parser.parse_args()
    journal = HOME / "journal.jsonl"
    if args.job == "snapshot":
        path = create_snapshot(HOME, os.getenv("A3_SNAPSHOT_DIR", "/mnt/agent-state/snapshots"))
        append_journal(journal, {"kind": "snapshot", "summary": f"Snapshot created: {path.name}"})
        emit_job("snapshot")
        return 0
    if args.job == "heartbeat":
        append_journal(journal, {"kind": "heartbeat", "summary": "Agent heartbeat"})
        emit_job("heartbeat")
        return 0
    events, emails, deadlines, source_errors = load_sources(include_email=args.job != "recap")
    if args.job == "recap":
        send_telegram(compose_recap(
            journal,
            today=local_date(),
            timezone_name=os.getenv("A3_TIMEZONE", "America/Los_Angeles"),
            events=events,
            deadlines=deadlines,
        ))
        append_journal(journal, {"kind": "job", "summary": "End-of-day recap delivered"})
        emit_job("recap", delivered=1, sourceErrors=source_errors)
        return 0
    if args.job == "briefing":
        weather = None
        weather_available = False
        try:
            if os.getenv("A3_WEATHER_LAT") and os.getenv("A3_WEATHER_LON"):
                weather = current_weather(float(os.environ["A3_WEATHER_LAT"]), float(os.environ["A3_WEATHER_LON"]),
                                          timezone_name=os.getenv("A3_TIMEZONE", "America/Los_Angeles"))
                weather_available = True
        except (ValueError, KeyError, OSError):
            weather = "temporarily unavailable"
        send_telegram(compose_briefing(
            events,
            emails,
            deadlines,
            today=local_date(),
            weather=weather,
            timezone_name=os.getenv("A3_TIMEZONE", "America/Los_Angeles"),
        ))
        append_journal(journal, {"kind": "job", "summary": "Morning briefing delivered"})
        emit_job(
            "briefing",
            delivered=1,
            weatherProvider=WEATHER_PROVIDER,
            weatherAvailable=weather_available,
            sourceErrors=source_errors,
        )
        return 0
    dedup = Deduplicator(HOME / "alert-dedup.json")
    delivered = 0
    copies = 0
    for key, message, ttl in collect(events, emails, deadlines):
        if dedup.claim(key, ttl_seconds=ttl):
            send_telegram(message)
            delivered += 1
            if os.getenv("A3_ALERT_INBOX_COPY", "true") == "true" and os.getenv("IMAP_HOST"):
                try:
                    deliver_alert_copy(os.environ["IMAP_HOST"], os.environ["IMAP_USERNAME"], os.environ["IMAP_PASSWORD"], message)
                    copies += 1
                except (OSError, imaplib.IMAP4.error, RuntimeError, KeyError):
                    source_errors.append("alert_inbox_copy")
    append_journal(journal, {"kind": "job", "summary": f"Alert scan delivered {delivered} alert(s)"})
    emit_job("alerts", delivered=delivered, inboxCopies=copies, sourceErrors=source_errors)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as error:
        job_name = sys.argv[1] if len(sys.argv) > 1 else "unknown"
        emit_job(job_name, succeeded=False)
        print(json.dumps({"kind": "job_error", "job": job_name, "errorType": type(error).__name__}, separators=(",", ":")), flush=True)
        raise
