from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from deploy.web_ui import MAX_BODY, authorized, parse_content_length, run_job, validate_chat_body
import jobs.scheduler as scheduler


class SchedulerAndWebTests(unittest.TestCase):
    def test_content_length_validation(self):
        self.assertEqual(parse_content_length(None), 0)
        self.assertEqual(parse_content_length(str(MAX_BODY)), MAX_BODY)
        for value in ("invalid", "-1", "1.5"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_content_length(value)

    def test_chat_body_validation(self):
        self.assertIsNone(validate_chat_body(b'{"messages":[]}'))
        self.assertEqual(validate_chat_body(b"{"), "request body must be valid JSON")
        self.assertEqual(validate_chat_body(b"[]"), "request body must be a JSON object")
        self.assertEqual(validate_chat_body(None), "request body must be valid JSON")

    @patch.dict("os.environ", {"API_SERVER_KEY": "test-key"})
    def test_job_control_authentication_and_allowlist(self):
        self.assertTrue(authorized("Bearer test-key"))
        self.assertFalse(authorized("Bearer wrong"))
        self.assertEqual(run_job("briefing", "Bearer wrong")[0], 401)
        self.assertEqual(run_job("snapshot", "Bearer test-key")[0], 404)

    @patch.dict("os.environ", {"API_SERVER_KEY": "test-key"})
    @patch("deploy.web_ui.subprocess.run")
    def test_job_control_runs_only_named_job(self, run_mock):
        run_mock.return_value.returncode = 0
        status, payload = run_job("recap", "Bearer test-key")
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True, "job": "recap", "delivered": True})
        command = run_mock.call_args.args[0]
        self.assertEqual(command[-3:], ["-m", "jobs.runner", "recap"])

    def test_morning_schedule_contains_all_due_periodic_jobs(self):
        now = datetime(2026, 11, 12, 7, 30, tzinfo=ZoneInfo("America/Los_Angeles"))
        self.assertEqual(
            scheduler.due_jobs(now),
            [
                ("heartbeat", "2026-11-12T07:30"),
                ("alerts", "2026-11-12T07:30"),
                ("briefing", "2026-11-12"),
                ("snapshot", "2026-11-12T07:30"),
            ],
        )

    def test_recap_schedule_and_idle_minute(self):
        zone = ZoneInfo("America/Los_Angeles")
        recap = scheduler.due_jobs(datetime(2026, 11, 12, 21, 0, tzinfo=zone))
        self.assertIn(("recap", "2026-11-12"), recap)
        self.assertEqual(scheduler.due_jobs(datetime(2026, 11, 12, 20, 59, tzinfo=zone)), [])
        self.assertEqual(scheduler.due_jobs(datetime(2026, 11, 12, 23, 31, tzinfo=zone)), [])

    def test_daily_jobs_catch_up_after_restart_but_run_once(self):
        zone = ZoneInfo("America/Los_Angeles")
        late = scheduler.due_jobs(datetime(2026, 11, 12, 7, 41, tzinfo=zone))
        self.assertIn(("briefing", "2026-11-12"), late)
        self.assertNotIn(("briefing", "2026-11-12"), scheduler.due_jobs(datetime(2026, 11, 12, 9, 31, tzinfo=zone)))
        self.assertIn(("recap", "2026-11-12"), scheduler.due_jobs(datetime(2026, 11, 12, 21, 17, tzinfo=zone)))
        state = {"briefing": "2026-11-12"}
        pending = [job for job, key in late if state.get(job) != key]
        self.assertNotIn("briefing", pending)

    def test_scheduler_state_round_trip_and_invalid_shape_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            with patch.object(scheduler, "STATE", state_path):
                scheduler._save({"heartbeat": "key"})
                self.assertEqual(scheduler._load(), {"heartbeat": "key"})
                state_path.write_text(json.dumps(["wrong-shape"]), encoding="utf-8")
                self.assertEqual(scheduler._load(), {})
                state_path.write_text("{", encoding="utf-8")
                self.assertEqual(scheduler._load(), {})


if __name__ == "__main__":
    unittest.main()
