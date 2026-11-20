"""IMAP summaries, Gmail drafts, and approval-gated SMTP sending.

Drafts and alert copies are written with IMAP APPEND into the test mailbox;
that stores a message in a folder and never sends it, so Sent stays unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.header import decode_header, make_header
from email.parser import BytesParser
from html.parser import HTMLParser
import imaplib
import json
from pathlib import Path
import re
import smtplib
import tempfile
import time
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


class _VisibleHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hidden_depth = 0
        self.text: list[str] = []

    def handle_starttag(self, tag: str, _: list[tuple[str, str | None]]) -> None:
        if tag.casefold() in {"script", "style", "head", "title"}:
            self.hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style", "head", "title"} and self.hidden_depth:
            self.hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            self.text.append(data)


def _html_text(value: str) -> str:
    parser = _VisibleHTML()
    parser.feed(value)
    parser.close()
    return " ".join(parser.text)


def _decode(value: str | None) -> str:
    return str(make_header(decode_header(value or "")))


def _body(message: object) -> str:
    if getattr(message, "is_multipart")():
        for part in message.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in (part.get("Content-Disposition") or ""):
                return part.get_content()
        for part in message.walk():
            if part.get_content_type() == "text/html" and "attachment" not in (part.get("Content-Disposition") or ""):
                return _html_text(part.get_content())
        return ""
    if "attachment" in (message.get("Content-Disposition") or ""):
        return ""
    if message.get_content_type() == "text/plain":
        return message.get_content()
    if message.get_content_type() == "text/html":
        return _html_text(message.get_content())
    return ""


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
        return self.search(limit=limit, unread_only=True)

    def search(self, *, limit: int = 20, unread_only: bool = False, sender: str | None = None) -> list[MailSummary]:
        normalized_limit = max(0, min(int(limit), 50))
        if normalized_limit == 0:
            return []
        normalized_sender = (sender or "").strip()
        if normalized_sender and (len(normalized_sender) > 254 or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~@-]+", normalized_sender)):
            raise ValueError("invalid sender filter")
        with imaplib.IMAP4_SSL(self.host, self.port, timeout=15) as client:
            client.login(self.username, self.password)
            status, _ = client.select("INBOX", readonly=True)
            if status != "OK":
                raise RuntimeError("unable to open inbox")
            criteria = ["UNSEEN" if unread_only else "ALL"]
            if normalized_sender:
                criteria.extend(("FROM", f'"{normalized_sender}"'))
            status, data = client.search(None, *criteria)
            if status != "OK":
                raise RuntimeError("unable to search inbox")
            ids = data[0].split()[-normalized_limit:]
            result: list[MailSummary] = []
            for message_id in reversed(ids):
                status, payload = client.fetch(message_id, "(BODY.PEEK[])")
                if status == "OK" and payload and isinstance(payload[0], tuple):
                    result.append(parse_message(payload[0][1]))
            return result


_ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


def _header(value: str, limit: int = 300) -> str:
    """Single-line header value (blocks CR/LF header injection)."""
    return " ".join(str(value).split())[:limit]


def _drafts_folder(client: imaplib.IMAP4) -> str:
    status, rows = client.list()
    if status == "OK":
        for row in rows or []:
            line = row.decode("utf-8", "replace") if isinstance(row, bytes) else str(row)
            if "\\Drafts" in line:
                name = line.rsplit(' "/" ', 1)[-1].strip()
                return name if name.startswith('"') else f'"{name}"'
    return '"[Gmail]/Drafts"'


def _append(host: str, username: str, password: str, message: EmailMessage, *, drafts: bool, flags: str, port: int = 993) -> str:
    if not host or not username or not password:
        raise RuntimeError("IMAP is not configured")
    with imaplib.IMAP4_SSL(host, port, timeout=20) as client:
        client.login(username, password)
        folder = _drafts_folder(client) if drafts else "INBOX"
        status, _ = client.append(folder, flags, imaplib.Time2Internaldate(time.time()), message.as_bytes())
        if status != "OK":
            raise RuntimeError("IMAP append failed")
    return folder.strip('"')


def save_gmail_draft(
    host: str, username: str, password: str, recipient: str, subject: str, body: str, *, port: int = 993,
) -> str:
    """Store a draft in the mailbox's Drafts folder. Never sends; any well-formed recipient is allowed."""
    recipient = normalize_email(recipient)
    if not _ADDRESS.fullmatch(recipient or ""):
        raise ValueError("recipient must be one email address")
    message = EmailMessage()
    message["From"] = username
    message["To"] = recipient
    message["Subject"] = _header(subject) or "(no subject)"
    message.set_content(str(body)[:20_000])
    return _append(host, username, password, message, drafts=True, flags="(\\Draft)", port=port)


def deliver_alert_copy(host: str, username: str, password: str, text: str, *, port: int = 993) -> str:
    """Place a copy of a proactive alert in the test inbox (marked read, so it never re-triggers alerts)."""
    message = EmailMessage()
    message["From"] = f"A3 Assistant <{username}>"
    message["To"] = username
    message["Subject"] = _header(f"[A3 alert] {text.splitlines()[0] if text else 'Alert'}", 200)
    message.set_content(f"{text[:4000]}\n\nThis proactive alert was also delivered to Telegram. It was placed in this inbox directly and was not sent.")
    return _append(host, username, password, message, drafts=False, flags="(\\Seen)", port=port)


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
