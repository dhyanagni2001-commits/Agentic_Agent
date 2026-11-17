#!/bin/sh
set -eu

: "${PROJECT_ID:?Set PROJECT_ID}"
: "${START_TIME:?Set the immutable run start as RFC3339 UTC}"
END_TIME="${END_TIME:-$(date -u +%Y-%m-%dT%H:%M:%SZ)}"
OUT="${OUT:-evidence/48h-lifecycle.jsonl}"

gcloud logging read \
  "timestamp>=\"$START_TIME\" AND timestamp<=\"$END_TIME\" AND (jsonPayload.kind=\"job_result\" OR jsonPayload.kind=\"lifecycle\" OR jsonPayload.kind=\"isolation_report\" OR jsonPayload.kind=\"route_decision\" OR jsonPayload.kind=\"route_result\")" \
  --project="$PROJECT_ID" --order=asc --limit=50000 --format=json >"$OUT"

python3 - "$OUT" "$START_TIME" "$END_TIME" <<'PY'
from datetime import datetime
import json
import sys

path, start_raw, end_raw = sys.argv[1:]
start = datetime.fromisoformat(start_raw.replace("Z", "+00:00"))
end = datetime.fromisoformat(end_raw.replace("Z", "+00:00"))
if (end - start).total_seconds() < 48 * 3600:
    raise SystemExit("evidence interval is shorter than 48 hours")
records = json.load(open(path, encoding="utf-8"))
heartbeats = [item for item in records if item.get("jsonPayload", {}).get("job") == "heartbeat"]
snapshots = [item for item in records if item.get("jsonPayload", {}).get("job") == "snapshot"]
startups = [item for item in records if item.get("jsonPayload", {}).get("reason") == "startup"]
if len(heartbeats) < 48 * 12:
    raise SystemExit(f"insufficient heartbeats: {len(heartbeats)}")
if len(snapshots) < 48 * 4:
    raise SystemExit(f"insufficient snapshots: {len(snapshots)}")
print(json.dumps({"hours": (end-start).total_seconds()/3600, "heartbeats": len(heartbeats), "snapshots": len(snapshots), "startups": len(startups)}))
PY
