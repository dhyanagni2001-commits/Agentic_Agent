from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from memory.state import append_journal, create_snapshot, restore_latest


class MemoryTests(unittest.TestCase):
    def test_journal_and_snapshot_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home, bucket, restored = root / "home", root / "bucket", root / "restored"
            (home / "memory").mkdir(parents=True)
            (home / "SOUL.md").write_text("safe", encoding="utf-8")
            (home / "USER.md").write_text("Project Cardinal", encoding="utf-8")
            (home / "memory" / "fact.md").write_text("Project Cardinal", encoding="utf-8")
            (home / "calendar-cache.ics").write_text("cached", encoding="utf-8")
            with closing(sqlite3.connect(home / "state.db")) as db:
                db.execute("CREATE TABLE facts(value TEXT)")
                db.execute("INSERT INTO facts VALUES('survives')")
                db.commit()
            append_journal(home / "journal.jsonl", {"kind": "test"})
            archive = create_snapshot(home, bucket)
            self.assertTrue(archive.is_file())
            self.assertEqual(restore_latest(bucket, restored), archive)
            self.assertEqual((restored / "memory" / "fact.md").read_text(), "Project Cardinal")
            self.assertEqual((restored / "USER.md").read_text(), "Project Cardinal")
            self.assertEqual((restored / "calendar-cache.ics").read_text(), "cached")
            with closing(sqlite3.connect(restored / "state.db")) as db:
                self.assertEqual(db.execute("SELECT value FROM facts").fetchone()[0], "survives")

    def test_restore_rejects_zip_slip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bucket = root / "bucket"
            bucket.mkdir()
            archive = bucket / "snapshot-999.zip"
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("../escape", "bad")
            with self.assertRaises(ValueError):
                restore_latest(bucket, root / "home")

    def test_restore_rejects_absolute_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bucket = root / "bucket"
            bucket.mkdir()
            with zipfile.ZipFile(bucket / "snapshot-999.zip", "w") as output:
                output.writestr("/tmp/a3-escape", "bad")
            with self.assertRaises(ValueError):
                restore_latest(bucket, root / "home")

    def test_restore_rejects_symlink_members(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bucket = root / "bucket"
            bucket.mkdir()
            member = zipfile.ZipInfo("link")
            member.create_system = 3
            member.external_attr = 0o120777 << 16
            with zipfile.ZipFile(bucket / "snapshot-999.zip", "w") as output:
                output.writestr(member, "target")
            with self.assertRaisesRegex(ValueError, "symlink"):
                restore_latest(bucket, root / "home")

    def test_restore_rejects_oversized_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bucket = root / "bucket"
            bucket.mkdir()
            with zipfile.ZipFile(bucket / "snapshot-999.zip", "w") as output:
                output.writestr("large", "1234")
            with patch("memory.state.MAX_SNAPSHOT_BYTES", 3), self.assertRaisesRegex(ValueError, "limits"):
                restore_latest(bucket, root / "home")

    def test_restore_without_snapshots_is_a_noop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertIsNone(restore_latest(root / "missing", root / "home"))


if __name__ == "__main__":
    unittest.main()
