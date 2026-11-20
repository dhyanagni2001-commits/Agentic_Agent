#!/usr/bin/env python3
"""Export and validate the post-fix log for the submitted build.

The instructor's guidance on Piazza ("Regarding the 48 hour evidence"): a
redeployed build needs "a different log, to ensure you did not break
anything". This collects that log for the submitted build, using the same
checks as the 48-hour validator (run_window.analyze) except the 48-hour
duration, and adds routing counts. It refuses if the image or generation
changed during the window.

Usage: python3 evidence/build_log.py            (window: START .. now)
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_window as rw  # noqa: E402

import os

# Builds and their windows (first healthy response after deploy → next change):
#   final25, gen 37: 2026-11-18T18:47:16Z → 2026-11-19T04:25:30Z (frozen in final25-lifecycle.json)
#   final26, gen 38: 2026-11-19T04:33:56Z → submission (search limit 1 → 100; code identical)
BUILD = os.getenv("A3_BUILD", "final26")
BUILDS = {
    "final25": ("2026-11-18T18:47:16Z", "20261118-final25", "37"),
    "final26": ("2026-11-19T04:33:56Z", "20261118-final26", "38"),
}
START, IMAGE_TAG, GENERATION = BUILDS[BUILD]
OUT = rw.EVIDENCE / f"{BUILD}-lifecycle.json"


def main() -> None:
    metadata = rw.instance_metadata()
    if not metadata["image"].endswith(IMAGE_TAG) or str(metadata["generation"]) != GENERATION:
        raise SystemExit(f"Instance changed during the window: {metadata}")
    started, ended = rw.parse_time(START), rw.utcnow()
    lifecycle = json.loads(rw.run(
        "gcloud", "logging", "read", rw.evidence_log_query(START, rw.iso(ended)),
        "--project", rw.PROJECT, "--limit=20000", "--order=asc", "--format=json",
    ) or "[]")
    records, summary = rw.analyze(lifecycle, started, ended)
    summary["checks"].pop("durationAtLeast48Hours", None)
    summary["restarts"] = sum(1 for record in records if record.get("kind") == "isolation_report")
    routes = json.loads(rw.run(
        "gcloud", "logging", "read",
        f'resource.type="cloud_run_instance" AND jsonPayload.kind="route_result" '
        f'AND timestamp>="{START}" AND timestamp<="{rw.iso(ended)}"',
        "--project", rw.PROJECT, "--limit=20000", "--format=json",
    ) or "[]")
    summary["routes"] = dict(Counter(
        f'{entry["jsonPayload"].get("target")}/{entry["jsonPayload"].get("reason")}' for entry in routes
    ))
    summary["build"] = {"imageTag": IMAGE_TAG, "generation": GENERATION}
    summary["valid"] = all(summary["checks"].values())
    OUT.write_text(json.dumps({"summary": summary, "records": records}, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
