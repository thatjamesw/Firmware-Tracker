import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from health import build_sync_status
from manage_devices import update_health


class HealthTests(unittest.TestCase):
    def test_scan_and_device_edit_count_manual_fallback_separately(self):
        manual = dict(device_id="recorder", status="ok", vendor="static", used_fallback=True,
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
