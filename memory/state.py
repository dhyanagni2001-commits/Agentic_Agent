"""Append-only journal and consistent local-to-bucket snapshots."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import zipfile
from typing import Any, Iterable


MAX_SNAPSHOT_FILES = 10_000
MAX_SNAPSHOT_BYTES = 250_000_000


def append_journal(path: str | Path, event: dict[str, Any]) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    record = dict(event)
    record.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
    with destination.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle, fcntl.LOCK_UN)


def _sqlite_backup(source: Path, destination: Path) -> None:
    with closing(sqlite3.connect(source)) as source_db, closing(sqlite3.connect(destination)) as destination_db:
        source_db.backup(destination_db)


def create_snapshot(home: str | Path, bucket_directory: str | Path, *, include: Iterable[str] = ("SOUL.md", "USER.md", "deadlines.md", "memory", "profile", "state.db", "approvals.db", "journal.jsonl", "scheduler-state.json", "alert-dedup.json", "calendar-cache.ics")) -> Path:
    source_root = Path(home).resolve()
    bucket_root = Path(bucket_directory)
    bucket_root.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    with tempfile.TemporaryDirectory(prefix="a3-snapshot-") as temporary_name:
        temporary = Path(temporary_name)
        archive = temporary / f"snapshot-{timestamp}.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
            for relative_name in include:
                candidate = (source_root / relative_name).resolve()
                try:
                    candidate.relative_to(source_root)
                except ValueError:
                    continue
                if not candidate.exists() or candidate.is_symlink():
                    continue
                paths = [candidate] if candidate.is_file() else [path for path in candidate.rglob("*") if path.is_file() and not path.is_symlink()]
                for path in paths:
                    relative = path.relative_to(source_root)
                    if path.suffix in {".db", ".sqlite", ".sqlite3"}:
                        backup = temporary / relative
                        backup.parent.mkdir(parents=True, exist_ok=True)
                        _sqlite_backup(path, backup)
                        output.write(backup, relative)
                    else:
                        output.write(path, relative)
        destination = bucket_root / archive.name
        partial = bucket_root / f".{archive.name}.partial"
        shutil.copyfile(archive, partial)
        partial.replace(destination)
    return destination


def restore_latest(bucket_directory: str | Path, home: str | Path) -> Path | None:
    archives = sorted(Path(bucket_directory).glob("snapshot-*.zip"))
    if not archives:
        return None
    latest = archives[-1]
    destination = Path(home).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(latest) as archive:
        members = archive.infolist()
        if len(members) > MAX_SNAPSHOT_FILES or sum(member.file_size for member in members) > MAX_SNAPSHOT_BYTES:
            raise ValueError("snapshot exceeds extraction limits")
        for member in members:
            if member.flag_bits & 0x1:
                raise ValueError("encrypted snapshot members are not supported")
            mode = member.external_attr >> 16
            if mode and (mode & 0o170000) == 0o120000:
                raise ValueError("snapshot symlinks are not allowed")
            target = (destination / member.filename).resolve()
            try:
                target.relative_to(destination)
            except ValueError as exc:
                raise ValueError("unsafe snapshot member") from exc
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
    return latest
