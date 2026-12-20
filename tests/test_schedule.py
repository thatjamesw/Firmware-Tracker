import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_schedule import published_today


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 3, 29, 6, tzinfo=timezone.utc)
        self.scan = "2026-03-29T04:00:00Z"
        self.run = {"head_sha": "published", "conclusion": "success", "created_at": "2026-03-29T05:00:00Z"}
        self.runs = {"workflow_runs": [self.run]}

    def test_local_midnight_on_clock_change_days(self):
        for day, midnight in (("2026-03-29", "2026-03-28T22:00:00Z"), ("2026-10-25", "2026-10-24T21:00:00Z")):
            now = datetime.fromisoformat(day + "T06:00:00+00:00")
            self.run["created_at"] = day + "T05:00:00Z"
            self.assertTrue(published_today(midnight, "published", now, Mock(return_value=self.runs)))

    def test_stale_or_future_scan_avoids_api_calls(self):
        api = Mock()
        for stamp in ("", "2026-03-28T21:59:59Z", "2026-03-29T07:00:00Z"):
            self.assertFalse(published_today(stamp, "published", self.now, api))
        api.assert_not_called()

    def test_missing_failed_or_earlier_deployment(self):
        for runs in ([], [self.run | {"conclusion": "failure"}], [self.run | {"created_at": "2026-03-29T03:59:59Z"}]):
            api = Mock(return_value={"workflow_runs": runs})
            self.assertFalse(published_today(self.scan, "published", self.now, api))

    def test_changes_since_publication(self):
        readme = {"filename": "README.md"}
        for files, skip in (([readme], True), ([readme] * 300, False), ([{"filename": "scripts/a.py"}], False),
                            ([readme | {"previous_filename": "docs/old.md"}], False)):
            api = Mock(side_effect=[self.runs, {"status": "ahead", "files": files}])
            self.assertEqual(published_today(self.scan, "main", self.now, api), skip)
