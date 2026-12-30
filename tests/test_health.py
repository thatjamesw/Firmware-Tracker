import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from domain.health import build_sync_status, update_health


class HealthTests(unittest.TestCase):
    def test_scan_and_device_edit_count_manual_fallback_separately(self):
        manual = dict(device_id="recorder", status="ok", vendor="static", used_source_index=1,
                      previous_attempts=[{"status": "error", "reason": "blocked"}],
                      used_source={"manual_verified_utc": "2026-09-28T10:16:00Z"})
        status = build_sync_status([manual, dict(device_id="camera", status="ok", vendor="sony")])
        counts = status["health_counts"].copy()
        update_health({"sources": {"sync_status": status}}, "recorder", manual)
        self.assertEqual(status["health_counts"], counts)
        self.assertEqual(counts["manual_fallback"], 1)
        self.assertEqual(counts["ok"], 1)

    def test_edit_does_not_increment_unrelated_failures_or_advance_scan_time(self):
        failed = dict(device_id="camera", vendor="sony", status="error", reason="no entries")
        status = build_sync_status([failed])
        status["last_run_utc"] = "prior"
        payload = {"sources": {"sync_status": status}}
        update_health(payload, "lens", dict(status="ok", vendor="sony"))
        self.assertEqual(status["last_run_utc"], "prior")
        self.assertEqual(status["vendor_health"]["sony"]["consecutive_failures"], 1)
        self.assertEqual(status["vendor_health"]["sony"]["ok_count"], 1)
        update_health(payload, "camera", None)
        self.assertEqual(status["vendor_health"]["sony"]["status"], "ok")
        self.assertEqual(status["max_issue_streak_days"], 0)

    def test_sync_status_tracks_issue_streak_days(self) -> None:
        prior = {"issue_streaks": {"dji:wa150": 2}}
        results = [
            {"device_id": "wa150", "status": "error", "reason": "HTTP Error 404", "vendor": "dji"},
            {"device_id": "wa520", "status": "ok", "reason": "", "vendor": "dji"},
        ]

        status = build_sync_status(results, prior)
        self.assertEqual(status["max_issue_streak_days"], 3)
        self.assertEqual(status["issue_streaks"]["dji:wa150"], 3)
        self.assertEqual(status["issues"][0]["streak_days"], 3)
        self.assertEqual(status["device_health"]["wa150"]["consecutive_failures"], 1)
        self.assertEqual(status["device_health"]["wa520"]["consecutive_failures"], 0)

    def test_manual_fallback_counts_failed_live_scans_and_keeps_review_warning(self):
        from reporting.sync_report import render_report
        result = dict(device_id="cam", status="ok", vendor="static", used_source_index=1,
                      used_source={}, previous_attempts=[{"status": "error", "reason": "blocked" * 60}])
        status = build_sync_status([result], build_sync_status([result]))
        self.assertEqual(status["device_health"]["cam"]["consecutive_failures"], 2)
        payload = {"sources": {"sync_status": status}, "firmware_index": {},
                   "categories": {"a": {"devices": {"cam": "Camera"}}}}
        report = render_report(payload, payload, {"cam": ["Attention required: 93 days"]})
        self.assertIn("Attention required: 93 days", report)
        recovered = build_sync_status([dict(device_id="cam", vendor="atomos", status="ok")], status)
        self.assertEqual(recovered["device_health"]["cam"]["consecutive_failures"], 0)

    def test_issue_days_use_utc_dates_while_attempts_count_every_run(self):
        failure = dict(device_id="cam", vendor="sony", status="error", reason="broken")
        status = {}
        for attempt, (now, days) in enumerate([
            ("2026-12-01T23:00:00Z", 1),
            ("2026-12-02T00:30:00+01:00", 1),
            ("2026-12-02T00:00:00Z", 2),
            ("2026-12-05T00:00:00Z", 5),
        ], 1):
            status = build_sync_status([failure], status, now=now)
            self.assertEqual(status["device_health"]["cam"]["consecutive_failures"], attempt)
            self.assertEqual(status["issues"][0]["streak_days"], days)
            self.assertEqual(status["max_issue_streak_days"], days)
        status = build_sync_status([dict(failure, status="ok")], status)
        self.assertEqual(build_sync_status([failure], status)["max_issue_streak_days"], 1)
