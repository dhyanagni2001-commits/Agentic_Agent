#!/usr/bin/env python3
"""Start and validate the assignment's uninterrupted 48-hour evidence window."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
STATE = EVIDENCE / "48h-window.json"
RAW = EVIDENCE / "48h-lifecycle-raw.json"
SANITIZED = EVIDENCE / "48h-lifecycle.json"
PROJECT = os.getenv("PROJECT_ID", "bold-zoo-510918-h1")
REGION = os.getenv("REGION", "us-west1")
INSTANCE = os.getenv("A3_INSTANCE", "a3-agent")
URL = os.getenv("A3_PUBLIC_URL", "https://a3-agent-216451335427.us-west1.run.app")
MAX_HEARTBEAT_GAP_SECONDS = 10 * 60
MAX_SNAPSHOT_GAP_SECONDS = 35 * 60


def run(*args: str) -> str:
    return subprocess.run(args, cwd=ROOT, check=True, text=True, capture_output=True).stdout.strip()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def source_hash() -> str:
    digest = hashlib.sha256()
    roots = ["router", "plugins", "skills", "jobs", "memory", "deploy", "local", "profile"]
    files = [ROOT / "pyproject.toml", ROOT / "cloudbuild.yaml"]
    for directory in roots:
        files.extend(path for path in (ROOT / directory).rglob("*") if path.is_file())
    for path in sorted(files):
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def extract_instance_metadata(data: dict) -> dict[str, str]:
    try:
        image = data["spec"]["containers"][0]["image"]
        generation = data["metadata"]["generation"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("unexpected Cloud Run Instance description") from exc
    if not isinstance(image, str) or not image:
        raise ValueError("Cloud Run Instance image is missing")
    return {"image": image, "generation": str(generation)}


def instance_metadata() -> dict[str, str]:
    output = run(
        "gcloud", "beta", "run", "instances", "describe", INSTANCE,
        "--project", PROJECT, "--region", REGION, "--format=json",
    )
    return extract_instance_metadata(json.loads(output))


def calendar_status() -> dict[str, int]:
    secret = run(
        "gcloud", "secrets", "versions", "access", "latest",
        "--secret=calendar-ics-url", "--project", PROJECT,
    )
    os.environ["CALENDAR_ICS_URL"] = secret
    from skills.calendar_skill import conflicts, fetch_ical

    events = fetch_ical(secret)
    now = utcnow()
    future = [event for event in events if event.end.astimezone(timezone.utc) >= now]
    return {"total": len(events), "future": len(future), "conflicts": len(conflicts(future))}


def start() -> None:
    if STATE.exists() and json.loads(STATE.read_text()).get("status") == "active":
        raise SystemExit("An active 48-hour window already exists; refusing to overwrite it.")
    with urlopen(f"{URL}/health", timeout=15) as response:
        health = json.load(response)
    if health.get("status") != "ok":
        raise SystemExit("Public health check is not OK.")
    calendar = calendar_status()
    if calendar["future"] < 3 or calendar["conflicts"] < 1:
        raise SystemExit(
            f"Calendar prerequisite failed: future={calendar['future']}, conflicts={calendar['conflicts']} "
            "(need at least 3 future events and 1 conflict)."
        )
    if subprocess.run(["pgrep", "-x", "caffeinate"], capture_output=True).returncode:
        raise SystemExit("caffeinate is not running.")
    run("curl", "-fsS", "--max-time", "3", "http://127.0.0.1:11434/api/tags")
    metadata = instance_metadata()
    started = utcnow()
    payload = {
        "status": "active",
        "startedAt": iso(started),
        "earliestValidEnd": iso(started + timedelta(hours=48)),
        "project": PROJECT,
        "region": REGION,
        "instance": INSTANCE,
        "publicUrl": URL,
        **metadata,
        "sourceHash": source_hash(),
        "calendarAtStart": calendar,
    }
    STATE.write_text(json.dumps(payload, indent=2) + "\n")
    print(json.dumps(payload, indent=2))


def analyze(entries: list[dict], started: datetime, ended: datetime) -> tuple[list[dict], dict]:
    records: list[dict] = []
    allowed = {"kind", "job", "succeeded", "delivered", "reason", "event", "status", "timestamp"}
    for entry in entries:
        payload = entry.get("jsonPayload")
        if not isinstance(payload, dict):
            continue
        kind = payload.get("kind")
        if kind not in {"heartbeat", "job_result", "lifecycle", "isolation_report"}:
            continue
        record = {key: payload[key] for key in allowed if key in payload}
        record["logTimestamp"] = entry.get("timestamp")
        records.append(record)

    def times(kind: str, job: str | None = None) -> list[datetime]:
        found = []
        for record in records:
            if record.get("kind") != kind or (job and record.get("job") != job):
                continue
            value = record.get("logTimestamp") or record.get("timestamp")
            if value:
                found.append(parse_time(value))
        return sorted(found)

    def maximum_gap(values: list[datetime]) -> float | None:
        points = [started, *values, ended]
        return max((right - left).total_seconds() for left, right in zip(points, points[1:])) if len(points) > 1 else None

    heartbeats = times("job_result", "heartbeat")
    snapshots = times("job_result", "snapshot")
    jobs = [record for record in records if record.get("kind") == "job_result"]
    failed = [record for record in jobs if record.get("succeeded") is False]
    recovered_failed = []
    unrecovered_failed = []
    for failure in failed:
        failure_time_value = failure.get("logTimestamp") or failure.get("timestamp")
        failure_time = parse_time(failure_time_value) if failure_time_value else None
        recovered = any(
            candidate.get("job") == failure.get("job")
            and candidate.get("succeeded") is True
            and failure_time is not None
            and parse_time(candidate.get("logTimestamp") or candidate.get("timestamp")) > failure_time
            for candidate in jobs
            if candidate.get("logTimestamp") or candidate.get("timestamp")
        )
        (recovered_failed if recovered else unrecovered_failed).append(failure)
    counts = {name: sum(record.get("job") == name for record in jobs) for name in ("heartbeat", "snapshot", "alerts", "briefing", "recap")}
    duration = (ended - started).total_seconds()
    heartbeat_gap = maximum_gap(heartbeats)
    snapshot_gap = maximum_gap(snapshots)
    checks = {
        "durationAtLeast48Hours": duration >= 48 * 3600,
        "heartbeatCoverage": bool(heartbeats) and heartbeat_gap is not None and heartbeat_gap <= MAX_HEARTBEAT_GAP_SECONDS,
        "snapshotCoverage": bool(snapshots) and snapshot_gap is not None and snapshot_gap <= MAX_SNAPSHOT_GAP_SECONDS,
        "allJobFailuresRecovered": not unrecovered_failed,
        "briefingObserved": counts["briefing"] >= 1,
        "recapObserved": counts["recap"] >= 1,
        "alertsObserved": counts["alerts"] >= 1,
    }
    summary = {
        "startedAt": iso(started),
        "endedAt": iso(ended),
        "durationSeconds": int(duration),
        "counts": counts,
        "maximumHeartbeatGapSeconds": heartbeat_gap,
        "maximumSnapshotGapSeconds": snapshot_gap,
        "failedJobs": len(failed),
        "recoveredFailedJobs": len(recovered_failed),
        "unrecoveredFailedJobs": len(unrecovered_failed),
        "checks": checks,
        "valid": all(checks.values()),
    }
    return records, summary


def evidence_log_query(started_at: str, ended_at: str) -> str:
    kinds = (
        '(jsonPayload.kind="heartbeat" OR jsonPayload.kind="job_result" OR '
        'jsonPayload.kind="lifecycle" OR jsonPayload.kind="isolation_report")'
    )
    return (
        f'resource.type="cloud_run_instance" AND resource.labels.instance_name="{INSTANCE}" '
        f'AND timestamp>="{started_at}" AND timestamp<="{ended_at}" AND {kinds}'
    )


def finalize() -> None:
    if not STATE.exists():
        raise SystemExit("No 48-hour window state exists.")
    state = json.loads(STATE.read_text())
    if state.get("status") != "active":
        raise SystemExit(f"Window status is {state.get('status')!r}, not active.")
    started = parse_time(state["startedAt"])
    ended = utcnow()
    if ended < parse_time(state["earliestValidEnd"]):
        remaining = parse_time(state["earliestValidEnd"]) - ended
        raise SystemExit(f"48-hour window is not complete; remaining={remaining}.")
    metadata = instance_metadata()
    if metadata != {"image": state["image"], "generation": state["generation"]}:
        raise SystemExit("Instance image or configuration generation changed during the window.")
    query = evidence_log_query(state["startedAt"], iso(ended))
    output = run(
        "gcloud", "logging", "read", query, "--project", PROJECT,
        "--limit=10000", "--order=asc", "--format=json",
    )
    RAW.write_text(output + "\n")
    records, summary = analyze(json.loads(output), started, ended)
    SANITIZED.write_text(json.dumps({"summary": summary, "records": records}, indent=2) + "\n")
    if not summary["valid"]:
        raise SystemExit(f"48-hour evidence validation failed: {json.dumps(summary['checks'], sort_keys=True)}")
    state.update({"status": "complete", "endedAt": iso(ended), "validation": summary})
    STATE.write_text(json.dumps(state, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"start", "finalize"}:
        raise SystemExit(f"Usage: {sys.argv[0]} start|finalize")
    start() if sys.argv[1] == "start" else finalize()
