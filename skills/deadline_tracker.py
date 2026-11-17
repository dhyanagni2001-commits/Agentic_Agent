"""Deadline tracker suitable for extraction into a public Hermes skill tap."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import re
import subprocess


DEADLINE_RE = re.compile(r"^\s*[-*]\s*(?:\[[ xX]\]\s*)?(?P<name>.+?)\s*\|\s*(?P<date>\d{4}-\d{2}-\d{2})(?:\s*\|\s*(?P<repo>.+))?\s*$")


@dataclass(frozen=True)
class Deadline:
    name: str
    due: date
    repository: Path | None = None

    def days_remaining(self, today: date) -> int:
        return (self.due - today).days


def parse_deadlines(text: str, *, base: str | Path = ".") -> list[Deadline]:
    root = Path(base).resolve()
    results: list[Deadline] = []
    for line in text.splitlines():
        match = DEADLINE_RE.match(line)
        if not match:
            continue
        repository = None
        if match.group("repo"):
            candidate = (root / match.group("repo").strip()).resolve()
            try:
                candidate.relative_to(root)
            except ValueError as exc:
                raise ValueError("repository path escapes deadline directory") from exc
            repository = candidate
        results.append(Deadline(match.group("name").strip(), datetime.strptime(match.group("date"), "%Y-%m-%d").date(), repository))
    return sorted(results, key=lambda deadline: deadline.due)


def repository_dirty(repository: Path | None) -> bool | None:
    if repository is None or not repository.is_dir():
        return None
    result = subprocess.run(
        ["git", "-C", str(repository), "status", "--porcelain", "--untracked-files=normal"],
        capture_output=True, text=True, timeout=5, check=False,
    )
    return bool(result.stdout.strip()) if result.returncode == 0 else None


def report(deadlines: list[Deadline], *, today: date | None = None) -> list[dict[str, object]]:
    current = today or date.today()
    return [{
        "name": item.name,
        "due": item.due.isoformat(),
        "daysRemaining": item.days_remaining(current),
        "repositoryDirty": repository_dirty(item.repository),
    } for item in deadlines]
