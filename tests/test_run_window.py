from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import unittest


SPEC = importlib.util.spec_from_file_location("run_window", Path(__file__).parents[1] / "evidence" / "run_window.py")
run_window = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(run_window)


class RunWindowTests(unittest.TestCase):
    def test_instance_metadata_matches_gcloud_schema(self):
        data = {"metadata": {"generation": 7}, "spec": {"containers": [{"image": "repo/image:tag"}]}}
        self.assertEqual(
            run_window.extract_instance_metadata(data),
            {"image": "repo/image:tag", "generation": "7"},
        )
        with self.assertRaises(ValueError):
            run_window.extract_instance_metadata({})

    def test_complete_interval_passes(self):
        start = datetime(2026, 11, 12, tzinfo=timezone.utc)
        end = start + timedelta(hours=48)
        entries = []
        current = start
        while current <= end:
            entries.append({"timestamp": run_window.iso(current), "jsonPayload": {
                "kind": "job_result", "job": "heartbeat", "succeeded": True,
            }})
            if current.minute % 15 == 0:
                entries.append({"timestamp": run_window.iso(current), "jsonPayload": {
                    "kind": "job_result", "job": "snapshot", "succeeded": True,
                }})
            current += timedelta(minutes=5)
        for job in ("alerts", "briefing", "recap"):
            entries.append({"timestamp": run_window.iso(start + timedelta(hours=1)), "jsonPayload": {
                "kind": "job_result", "job": job, "succeeded": True,
            }})
        _, summary = run_window.analyze(entries, start, end)
        self.assertTrue(summary["valid"])

    def test_gap_and_failed_job_are_rejected(self):
        start = datetime(2026, 11, 12, tzinfo=timezone.utc)
        end = start + timedelta(hours=48)
        entries = [{"timestamp": run_window.iso(start), "jsonPayload": {
            "kind": "job_result", "job": "heartbeat", "succeeded": False,
        }}]
        _, summary = run_window.analyze(entries, start, end)
        self.assertFalse(summary["valid"])
        self.assertFalse(summary["checks"]["heartbeatCoverage"])
        self.assertFalse(summary["checks"]["allJobFailuresRecovered"])

    def test_transient_job_failure_with_later_success_is_recovered(self):
        start = datetime(2026, 11, 12, tzinfo=timezone.utc)
        end = start + timedelta(hours=1)
        entries = [
            {"timestamp": run_window.iso(start + timedelta(minutes=10)), "jsonPayload": {
                "kind": "job_result", "job": "alerts", "succeeded": False,
            }},
            {"timestamp": run_window.iso(start + timedelta(minutes=20)), "jsonPayload": {
                "kind": "job_result", "job": "alerts", "succeeded": True,
            }},
        ]
        _, summary = run_window.analyze(entries, start, end)
        self.assertEqual(summary["failedJobs"], 1)
        self.assertEqual(summary["recoveredFailedJobs"], 1)
        self.assertEqual(summary["unrecoveredFailedJobs"], 0)
        self.assertTrue(summary["checks"]["allJobFailuresRecovered"])

    def test_one_missed_snapshot_cycle_is_tolerated(self):
        start = datetime(2026, 11, 12, tzinfo=timezone.utc)
        end = start + timedelta(minutes=30)
        entries = []
        for minute in range(0, 31, 5):
            entries.append({"timestamp": run_window.iso(start + timedelta(minutes=minute)), "jsonPayload": {
                "kind": "job_result", "job": "heartbeat", "succeeded": True,
            }})
        for minute in (0, 30):
            entries.append({"timestamp": run_window.iso(start + timedelta(minutes=minute)), "jsonPayload": {
                "kind": "job_result", "job": "snapshot", "succeeded": True,
            }})
        _, summary = run_window.analyze(entries, start, end)
        self.assertTrue(summary["checks"]["heartbeatCoverage"])
        self.assertTrue(summary["checks"]["snapshotCoverage"])

    def test_source_hash_is_stable(self):
        self.assertEqual(run_window.source_hash(), run_window.source_hash())

    def test_evidence_query_filters_before_log_limit(self):
        query = run_window.evidence_log_query("2026-11-12T00:00:00Z", "2026-11-14T00:00:00Z")
        self.assertIn('jsonPayload.kind="job_result"', query)
        self.assertIn('jsonPayload.kind="lifecycle"', query)
        self.assertIn('timestamp>="2026-11-12T00:00:00Z"', query)


if __name__ == "__main__":
    unittest.main()
