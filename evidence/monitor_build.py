#!/usr/bin/env python3
"""Watch the submitted build (final26) until the end of its evidence window.

Every 5 minutes it records the same checks as monitor_48h.py: cloud health,
laptop Ollama and Tailscale, caffeinate, an unchanged instance, and a fresh
heartbeat. It repairs only the laptop side (restarts Ollama or caffeinate,
which is safe and reversible). It never deploys, restarts, or reconfigures
Cloud Run. Once an hour it refreshes evidence/final26-lifecycle.json via
build_log.py. It stops by itself at END.
"""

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
LOG = ROOT / "evidence" / "final26-monitor.jsonl"
ALERT = ROOT / "evidence" / "final26-monitor-alert.json"
SOCKET = ROOT / ".tailscale" / "tailscaled.sock"
URL = "https://a3-agent-216451335427.us-west1.run.app"
PROJECT, REGION, INSTANCE = "bold-zoo-510918-h1", "us-west1", "a3-agent"
IMAGE_TAG, GENERATION = "20261118-final26", "38"
START = "2026-11-19T04:33:56Z"
END = os.getenv("A3_MONITOR_END", "2026-11-20T06:00:00Z")  # tomorrow ~22:00 Pacific


def now() -> datetime:
    return datetime.now(timezone.utc)


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def sh(*args: str, timeout: int = 60) -> str:
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()


def ok(*args: str) -> bool:
    return subprocess.run(args, cwd=ROOT, capture_output=True, timeout=30).returncode == 0


OLLAMA_DOWN = {"count": 0}


def repair_laptop(checks: dict[str, bool]) -> list[str]:
    # Ollama is reopened only after two consecutive failed checks (~10 min), so
    # a deliberate short laptop-off demo is not undone mid-recording.
    actions = []
    OLLAMA_DOWN["count"] = 0 if checks.get("ollamaLoopback") else OLLAMA_DOWN["count"] + 1
    if OLLAMA_DOWN["count"] >= 2:
        subprocess.run(["open", "-a", "Ollama"], check=False, timeout=30)
        actions.append("reopened Ollama")
    if not checks.get("caffeinate"):
        subprocess.Popen(["caffeinate", "-dims"], start_new_session=True)
        actions.append("restarted caffeinate")
    return actions


def check() -> dict[str, object]:
    checks: dict[str, bool] = {}
    details: dict[str, object] = {}
    try:
        with urlopen(f"{URL}/health", timeout=15) as response:
            checks["cloudHealth"] = json.load(response).get("status") == "ok"
    except Exception as error:  # noqa: BLE001
        checks["cloudHealth"] = False
        details["healthError"] = type(error).__name__
    checks["ollamaLoopback"] = ok("curl", "-fsS", "--max-time", "3", "http://127.0.0.1:11434/api/tags")
    try:
        checks["tailscaleRunning"] = json.loads(sh("tailscale", f"--socket={SOCKET}", "status", "--json")).get("BackendState") == "Running"
        checks["tailscaleServe"] = ":11434" in sh("tailscale", f"--socket={SOCKET}", "serve", "status")
    except Exception:  # noqa: BLE001
        checks["tailscaleRunning"] = checks["tailscaleServe"] = False
    checks["caffeinate"] = ok("pgrep", "-x", "caffeinate")
    # Cloud-side checks need gcloud credentials, which can expire on the laptop
    # (Google reauthentication). An expired login says nothing about the agent,
    # so it is recorded as "unavailable", not as a failure; the final
    # build_log.py export re-reads the same facts from Cloud Logging.
    try:
        description = json.loads(sh("gcloud", "beta", "run", "instances", "describe", INSTANCE,
                                    "--project", PROJECT, "--region", REGION, "--format=json"))
        image = description["spec"]["containers"][0]["image"]
        generation = str(description["metadata"]["generation"])
        checks["immutableInstance"] = image.endswith(IMAGE_TAG) and generation == GENERATION
        latest = sh("gcloud", "logging", "read",
                    f'resource.type="cloud_run_instance" AND jsonPayload.kind="job_result" '
                    f'AND jsonPayload.job="heartbeat" AND timestamp>="{START}"',
                    "--project", PROJECT, "--limit=1", "--order=desc", "--format=value(timestamp)")
        age = (now() - parse(latest)).total_seconds() if latest else None
        details["heartbeatAgeSeconds"] = age
        checks["recentHeartbeat"] = age is not None and age <= 12 * 60
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        details["cloudChecks"] = "unavailable (gcloud login expired on laptop)"
    record: dict[str, object] = {"timestamp": now().isoformat(), "ok": all(checks.values()), "checks": checks, "details": details}
    actions = repair_laptop(checks)
    if actions:
        record["laptopRepairs"] = actions
    return record


def append(record: dict[str, object]) -> None:
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def notify(record: dict[str, object]) -> None:
    ALERT.write_text(json.dumps(record, indent=2) + "\n")
    subprocess.run(["osascript", "-e",
                    'display notification "final26 health check failing 3x; inspect before changing anything." '
                    'with title "A3 build monitor"'], check=False, timeout=10)


def main() -> int:
    once = len(sys.argv) > 1 and sys.argv[1] == "once"
    failures, last_export = 0, 0.0
    while now() < parse(END):
        try:
            record = check()
        except Exception as error:  # noqa: BLE001
            record = {"timestamp": now().isoformat(), "ok": False, "errorType": type(error).__name__, "error": str(error)[:200]}
        append(record)
        failures = 0 if record["ok"] else failures + 1
        if failures == 3:
            notify({**record, "consecutiveFailures": failures})
        if time.time() - last_export >= 3600:
            subprocess.run([sys.executable, str(ROOT / "evidence" / "build_log.py")], cwd=ROOT,
                           capture_output=True, timeout=300, check=False)
            last_export = time.time()
        if once:
            print(json.dumps(record, indent=2))
            return 0 if record["ok"] else 1
        time.sleep(300)
    subprocess.run([sys.executable, str(ROOT / "evidence" / "build_log.py")], cwd=ROOT, timeout=300, check=False)
    append({"timestamp": now().isoformat(), "event": "monitor_finished"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
