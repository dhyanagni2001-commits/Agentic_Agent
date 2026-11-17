"""Minimal SMTP implementation kept self-contained for the Hermes plugin host."""

from __future__ import annotations

from email.message import EmailMessage
import smtplib
from typing import Iterable

from .security import normalize_email


def send_message(
    recipient: str,
    subject: str,
    body: str,
    *,
    allowlist: Iterable[str],
    host: str,
    port: int,
    username: str,
    password: str,
) -> str:
    allowed = {normalize_email(item) for item in allowlist if item.strip()}
    recipient = normalize_email(recipient)
    if not recipient or recipient not in allowed:
        raise PermissionError("recipient is not allowlisted")
    if not host or not username or not password:
        raise RuntimeError("SMTP is not configured")
    message = EmailMessage()
    message["From"] = username
    message["To"] = recipient
    message["Subject"] = subject[:300]
    message.set_content(body[:20_000])
    with smtplib.SMTP_SSL(host, port, timeout=20) as client:
        client.login(username, password)
        refused = client.send_message(message)
    if refused:
        raise RuntimeError("SMTP server refused a recipient")
    return recipient
