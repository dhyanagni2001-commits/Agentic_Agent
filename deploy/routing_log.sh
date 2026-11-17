#!/bin/sh
set -eu
: "${PROJECT_ID:?Set PROJECT_ID}"
gcloud logging read 'jsonPayload.kind="route_decision" OR jsonPayload.kind="route_result" OR jsonPayload.kind="model_call"' \
  --project="$PROJECT_ID" --freshness=30m --order=desc --limit=30 \
  --format='table(timestamp.date("%H:%M:%S"),jsonPayload.kind,jsonPayload.requestId,jsonPayload.target,jsonPayload.servedModel,jsonPayload.reason,jsonPayload.succeeded,jsonPayload.latencyMs)'
