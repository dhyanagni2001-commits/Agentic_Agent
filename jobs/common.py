"""Shared delivery and deduplication primitives."""

from __future__ import annotations

import json
import fcntl
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def send_telegram(text: str, *, token: str | None = None, chat_id: str | None = None) -> None:
    token = token or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = chat_id or os.environ.get("TELEGRAM_ALLOWED_USER_ID", "")
    if not token or not chat_id:
        raise RuntimeError("Telegram delivery is not configured")
    request = Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=urlencode({"chat_id": chat_id, "text": text[:4096], "disable_web_page_preview": "true"}).encode(),
        method="POST",
    )
    with urlopen(request, timeout=15) as response:
        payload = json.loads(response.read(100_000))
    if not payload.get("ok"):
        raise RuntimeError("Telegram rejected delivery")


class Deduplicator:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _read(self) -> dict[str, float]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return {str(key): float(value) for key, value in data.items()}
        except (FileNotFoundError, ValueError, TypeError):
            return {}

    def claim(self, key: str, *, ttl_seconds: int) -> bool:
        if not key or ttl_seconds <= 0:
            raise ValueError("deduplication key and positive TTL are required")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        with lock_path.open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            now = time.time()
            state = {item: expiry for item, expiry in self._read().items() if expiry > now}
            if state.get(key, 0) > now:
                return False
            state[key] = now + ttl_seconds
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent, delete=False) as handle:
                json.dump(state, handle, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
                temporary = Path(handle.name)
            temporary.replace(self.path)
            return True
