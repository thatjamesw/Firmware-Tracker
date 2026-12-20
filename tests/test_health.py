import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fetch_firmware_details import build_sync_status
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
