"""Hermes hook entry points.

The adapter accepts keyword arguments so it remains forward-compatible with
minor Hermes hook signature additions.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping

from memory.state import append_journal

from .security import ApprovalStore, EmailSendPolicy


_HOME = Path(os.getenv("HERMES_HOME", str(Path.home() / ".hermes")))
_HOME.mkdir(parents=True, exist_ok=True)
_STORE = ApprovalStore(_HOME / "approvals.db")
_POLICY = EmailSendPolicy(_STORE, os.getenv("A3_EMAIL_RECIPIENT_ALLOWLIST", "").split(","))


def on_pre_tool_call(
    tool_name: str,
    args: Mapping[str, Any],
    session_id: str | None = None,
    platform: str | None = None,
    **_: Any,
) -> dict[str, str] | None:
    current_platform = platform or ""
    if not current_platform:
        try:
            from hermes_cli.plugin_session import session_surface

            current_platform = session_surface()
        except ImportError:
            current_platform = os.getenv("HERMES_SESSION_PLATFORM", "")
    decision = _POLICY.evaluate_hermes(tool_name, args, platform=current_platform)
    if decision and decision.get("action") == "block":
        recipient = EmailSendPolicy.recipient(args) or "an unlisted recipient"
        try:
            append_journal(Path(os.getenv("HERMES_HOME", str(_HOME))) / "journal.jsonl", {
                "kind": "email_blocked",
                "waiting": True,
                "summary": f"An email send to {recipient} was blocked ({current_platform or 'unknown surface'}); approve sends only in Telegram",
            })
        except OSError:
            pass
    return decision


def on_human_approval(approval_id: str, approver_id: str, **_: Any) -> dict[str, str]:
    """Consume a Telegram button callback into an approved policy record."""
    allowed = os.getenv("TELEGRAM_ALLOWED_USER_ID", "").split(",")
    result = _STORE.approve(approval_id, approver_id, allowed)
    return {"action": "allow" if result.allowed else "block", "message": result.reason}
