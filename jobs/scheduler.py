"""Single scheduler process with explicit Pacific time and no duplicate runs."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zoneinfo import ZoneInfo


ZONE = ZoneInfo(os.getenv("A3_TIMEZONE", "America/Los_Angeles"))
HOME = Path(os.getenv("HERMES_HOME", "/var/lib/hermes"))
STATE = HOME / "scheduler-state.json"


def _load() -> dict[str, str]:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return {str(key): str(value) for key, value in data.items()}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def _save(state: dict[str, str]) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    temporary.replace(STATE)


def due_jobs(now: datetime) -> list[tuple[str, str]]:
    jobs: list[tuple[str, str]] = []
    if now.minute % 5 == 0:
        jobs.append(("heartbeat", now.strftime("%Y-%m-%dT%H:%M")))
    if now.minute % 10 == 0:
        jobs.append(("alerts", now.strftime("%Y-%m-%dT%H:%M")))
    # Daily jobs use a catch-up window, not a single minute: if a planned 3-hour
    # restart or a platform restart overlaps 07:30 or 21:00, the job still runs
    # once when the scheduler comes back. The date key in persisted (and
    # snapshotted) scheduler state prevents a second run the same day.
    minutes = now.hour * 60 + now.minute
    if 7 * 60 + 30 <= minutes < 9 * 60 + 30:
        jobs.append(("briefing", now.strftime("%Y-%m-%d")))
    if 21 * 60 <= minutes < 23 * 60 + 30:
        jobs.append(("recap", now.strftime("%Y-%m-%d")))
    if now.minute % 15 == 0:
        jobs.append(("snapshot", now.strftime("%Y-%m-%dT%H:%M")))
    return jobs


def main() -> int:
    state = _load()
    while True:
        now = datetime.now(ZONE).replace(second=0, microsecond=0)
        for job, key in due_jobs(now):
            if state.get(job) == key:
                continue
            result = subprocess.run([sys.executable, "-m", "jobs.runner", job], check=False)
            if result.returncode == 0:
                state[job] = key
                _save(state)
        time.sleep(max(1, 60 - datetime.now().second))


if __name__ == "__main__":
    raise SystemExit(main())
