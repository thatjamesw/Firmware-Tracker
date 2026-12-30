import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from generate_index import browser_status


class BrowserStatusTests(unittest.TestCase):
    def test_preserve_display_fields_without_leaking_scanner_state_or_mutating_input(self):
        primary = dict(index=0, type="sony_cscs", status="error", consecutive_failures=2, reason="Timeout")
        secondary = dict(index=1, type="sony_cscs", status="ok", comparison="confirmed", checked_utc="stamp")
        display = dict(status="ok", last_success_utc="stamp", selected_index=1, verification="confirmed")
        device = dict(display, source_health=[dict(primary, id="hash"), dict(secondary, version="03")],
                      firmware_fingerprint={"digest": "hash"})
        manual = dict(status="manual_fallback", manual_verified_utc="verified", last_error_reason="HTTP 403")
        status = dict(last_run_utc="stamp", issues=[], max_issue_streak_days=0,
                      device_health={"sony": device, "ninja": manual}, vendor_health={"sony": {}})
        original = copy.deepcopy(status)
        output = browser_status(status)
        self.assertEqual(output, dict(last_run_utc="stamp", issues=[], max_issue_streak_days=0, device_health={
            "sony": dict(display, source_health=[primary, secondary]), "ninja": manual}))
        self.assertEqual(status, original)

    def test_empty_and_unlisted_sources(self):
        self.assertEqual(browser_status({}), {"device_health": {}})
        primary = dict(index=0, status="not_listed", consecutive_failures=0, reason="No listing")
        result = browser_status({"device_health": {"lens": {"status": "ok_empty", "source_health": [primary]}}})
        self.assertEqual(result["device_health"]["lens"]["source_health"], [{"index": 0, "status": "not_listed"}])
