"""Read-only IMAP summaries and local drafts; this module cannot send mail."""

from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.header import decode_header, make_header
from email.parser import BytesParser
import imaplib
import json
from pathlib import Path
import re
import smtplib
import tempfile
from typing import Iterable
from email.message import EmailMessage

from .security import normalize_email, sanitize_untrusted


@dataclass(frozen=True)
class MailSummary:
    message_id: str
    sender: str
    subject: str
    date: str
    preview: str
    urgent: bool


def _decode(value: str | None) -> str:
    return str(make_header(decode_header(value or "")))


def _body(message: object) -> str:
    if getattr(message, "is_multipart")():
        for part in message.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in (part.get("Content-Disposition") or ""):
                return part.get_content()
        return ""
    return message.get_content() if message.get_content_type() == "text/plain" else ""


def parse_message(raw: bytes) -> MailSummary:
    message = BytesParser(policy=policy.default).parsebytes(raw)
    subject = _decode(message.get("Subject"))[:300]
    body = re.sub(r"\s+", " ", _body(message)).strip()[:500]
    urgent = bool(re.search(r"\b(urgent|asap|today|deadline|time[- ]sensitive)\b", f"{subject} {body}", re.I))
    return MailSummary(
        message_id=(message.get("Message-ID") or "")[:300],
        sender=_decode(message.get("From"))[:300],
        subject=subject,
        date=(message.get("Date") or "")[:100],
        preview=sanitize_untrusted("email", body),
        urgent=urgent,
    )


class ImapReader:
    def __init__(self, host: str, username: str, password: str, *, port: int = 993) -> None:
        self.host, self.username, self.password, self.port = host, username, password, port

    def unread(self, *, limit: int = 10) -> list[MailSummary]:
        normalized_limit = max(0, min(int(limit), 50))
        if normalized_limit == 0:
            return []
        with imaplib.IMAP4_SSL(self.host, self.port, timeout=15) as client:
            client.login(self.username, self.password)
            status, _ = client.select("INBOX", readonly=True)
            if status != "OK":
                raise RuntimeError("unable to open inbox")
            status, data = client.search(None, "UNSEEN")
            if status != "OK":
                raise RuntimeError("unable to search inbox")
            ids = data[0].split()[-normalized_limit:]
            result: list[MailSummary] = []
            for message_id in reversed(ids):
                status, payload = client.fetch(message_id, "(BODY.PEEK[])")
                if status == "OK" and payload and isinstance(payload[0], tuple):
                    result.append(parse_message(payload[0][1]))
            return result


def save_draft(directory: str | Path, recipient: str, subject: str, body: str, *, allowlist: Iterable[str]) -> Path:
    allowed = {normalize_email(item) for item in allowlist}
    recipient = normalize_email(recipient)
    if recipient not in allowed:
        raise PermissionError("recipient is not allowlisted")
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    document = {"to": recipient, "subject": subject[:300], "body": body[:20_000], "status": "draft"}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=root, prefix=".draft-", delete=False) as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        temporary = Path(handle.name)
    destination = root / f"draft-{temporary.name.rsplit('-', 1)[-1]}.json"
    temporary.replace(destination)
    return destination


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
    """Send one plain-text message after the caller's policy gate approves it."""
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
