#!/usr/bin/env python3
"""Observe the active 48-hour run without changing runtime state."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "evidence" / "48h-window.json"
LOG = ROOT / "evidence" / "48h-monitor.jsonl"
ALERT = ROOT / "evidence" / "48h-monitor-alert.json"
SOCKET = ROOT / ".tailscale" / "tailscaled.sock"


def now() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def command(*args: str) -> str:
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True, timeout=30).stdout.strip()


def check() -> dict[str, object]:
    state = json.loads(STATE.read_text())
    checks: dict[str, bool] = {}
    details: dict[str, object] = {}
    with urlopen(f"{state['publicUrl']}/health", timeout=15) as response:
        health = json.load(response)
    checks["cloudHealth"] = health.get("status") == "ok"
    command("curl", "-fsS", "--max-time", "3", "http://127.0.0.1:11434/api/tags")
    checks["ollamaLoopback"] = True
    tailscale = json.loads(command("tailscale", f"--socket={SOCKET}", "status", "--json"))
    checks["tailscaleRunning"] = tailscale.get("BackendState") == "Running"
    checks["tailscaleServe"] = ":11434" in command("tailscale", f"--socket={SOCKET}", "serve", "status")
    checks["caffeinate"] = subprocess.run(["pgrep", "-x", "caffeinate"], capture_output=True).returncode == 0
    description = json.loads(command(
        "gcloud", "beta", "run", "instances", "describe", state["instance"],
        "--project", state["project"], "--region", state["region"], "--format=json",
    ))
    image = description["spec"]["containers"][0]["image"]
    generation = str(description["metadata"]["generation"])
    checks["immutableInstance"] = image == state["image"] and generation == state["generation"]
    query = (
        f'resource.type="cloud_run_instance" AND resource.labels.instance_name="{state["instance"]}" '
        f'AND jsonPayload.kind="job_result" AND jsonPayload.job="heartbeat" '
        f'AND timestamp>="{state["startedAt"]}"'
    )
    latest = command(
        "gcloud", "logging", "read", query, "--project", state["project"],
        "--limit=1", "--order=desc", "--format=value(timestamp)",
    )
    age = (now() - parse_time(latest)).total_seconds() if latest else None
    details["heartbeatAgeSeconds"] = age
    checks["recentHeartbeat"] = age is not None and age <= 12 * 60
    return {
        "timestamp": now().isoformat(),
        "ok": all(checks.values()),
        "checks": checks,
        "details": details,
    }


def append(record: dict[str, object]) -> None:
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def notify(record: dict[str, object]) -> None:
    ALERT.write_text(json.dumps(record, indent=2) + "\n")
    subprocess.run([
        "osascript", "-e",
        'display notification "Repeated Assignment 3 health failure; inspect before changing anything." with title "A3 48-hour monitor"',
    ], check=False, timeout=10)


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in {"once", "loop"}:
        raise SystemExit(f"Usage: {sys.argv[0]} once|loop")
    failures = 0
    while True:
        try:
            record = check()
        except Exception as error:
            record = {
                "timestamp": now().isoformat(),
                "ok": False,
                "errorType": type(error).__name__,
                "error": str(error),
            }
        append(record)
        failures = 0 if record["ok"] else failures + 1
        if failures == 3:
            notify({**record, "consecutiveFailures": failures})
        if sys.argv[1] == "once":
            print(json.dumps(record, indent=2))
            return 0 if record["ok"] else 1
        time.sleep(300)


if __name__ == "__main__":
    raise SystemExit(main())
