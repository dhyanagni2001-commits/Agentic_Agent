"""Structured routing logs that never include message content."""

from __future__ import annotations

import json
import logging
import time
from typing import Any


LOGGER = logging.getLogger("a3.routing")
ALLOWED_FIELDS = frozenset({"latencyMs", "reason", "servedModel", "succeeded", "target", "toolCount", "toolNames"})


def emit(kind: str, request_id: str, **fields: Any) -> None:
    safe = {
        "kind": kind,
        "requestId": request_id,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    safe.update({key: value for key, value in fields.items() if key in ALLOWED_FIELDS and value is not None})
    LOGGER.info(json.dumps(safe, separators=(",", ":"), sort_keys=True))
