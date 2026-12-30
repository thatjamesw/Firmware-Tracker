import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scanning import fallback as fallback_policy
from scanning import scanner as scan
from scanning.discovery import review_scan
from domain.health import build_sync_status
from tests.release_fixture import release
from infrastructure.validation import validate_payload_schema


def releases(version):
    return [release(version, "2026-01-01", "")]


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.backup = {"type": "dji_downloads", "url": "https://www.dji.com/backup"}
        self.source = dict(self.backup, url="https://www.dji.com/main", fallback_source=self.backup)
        self.prior = {}

    def check(self, *responses, day=1):
        stamp = f"2026-12-{day:02}T10:00:00Z"
        with patch.object(scan, "utc_now", return_value=stamp), patch.object(
            fallback_policy, "sync_device", side_effect=responses
        ) as handler:
            result = scan.process_device("cam", "Camera", self.source, 1, current=releases("1.0"),
                                         prior_health=self.prior)
        self.assertEqual(handler.call_count, len(responses))
        status = build_sync_status([result], {"device_health": {"cam": self.prior}})
        self.prior = status["device_health"]["cam"]
        validate_payload_schema({"sources": {"device_sources": {"cam": self.source}, "sync_status": status},
                                 "categories": {"a": {"title": "A", "devices": {"cam": "Camera"}}},
                                 "firmware_index": {"cam": {"releases": releases("1.0")}}})
        return result, status

    def test_weekly_refresh_and_early_version_change(self):
        self.check(releases("1.0"), releases("1.0"))
        self.check(releases("1.0"), day=7)
        self.assertIn("12-01", self.prior["source_health"][1]["checked_utc"])
        self.check(releases("1.0"), releases("1.0"), day=8)
        self.assertIn("12-08", self.prior["source_health"][1]["checked_utc"])
        self.check(releases("2.0"), releases("2.0"), day=9)
        self.assertEqual(self.prior["verification"], "confirmed")

    def test_conflict_blocks_publication_until_resolved(self):
        result, _ = self.check(releases("2.0"), releases("1.0"))
        self.assertEqual(result["status"], "guardrail_rejected")
        self.assertEqual([s["status"] for s in self.prior["source_health"]], ["ok", "ok"])
        self.check(releases("2.0"), TimeoutError(), day=2)
        self.assertEqual(self.prior["verification"], "conflict")
        self.check(TimeoutError(), TimeoutError(), day=3)
        self.assertEqual(self.prior["verification"], "conflict")
        self.check(releases("2.0"), releases("2.0"), day=4)
        self.assertEqual(self.prior["status"], "ok")

    def test_stale_primary_and_unavailable_secondary(self):
        self.check(releases("1.0"), TimeoutError())
        self.assertEqual(self.prior["status"], "ok")
        self.assertEqual(self.prior["verification"], "unavailable")
        self.check(releases("1.0"), releases("2.0"), day=9)
        self.assertEqual(self.prior["verification"], "conflict")

    def test_unavailable_is_retried_until_confirmed(self):
        for failure in (TimeoutError(), ValueError("parse failed"), []):
            self.prior = {}
            self.check(releases("1.0"), failure)
            self.assertEqual(self.prior["verification"], "unavailable")
            self.check(releases("1.0"), releases("1.0"), day=2)
            self.assertEqual(self.prior["verification"], "confirmed")
            self.check(releases("1.0"), day=3)

    def test_streaks_are_independent_and_reset_after_recovery(self):
        for day in range(1, 4):
            result, status = self.check(TimeoutError(), releases("1.0"), day=day)
        self.assertEqual(self.prior["consecutive_failures"], 0)
        self.assertIn("3 consecutive", str(review_scan([result], status, {}, {"cam": "Camera"})))
        self.check(releases("1.0"), releases("1.0"), day=4)
        self.assertEqual(self.prior["source_health"][0]["consecutive_failures"], 0)
        self.source["url"] += "/replacement"
        self.check(TimeoutError(), releases("1.0"), day=5)
        self.assertEqual(self.prior["source_health"][0]["consecutive_failures"], 1)

    def test_fragments_cannot_corroborate_the_same_endpoint(self):
        self.backup["url"] = self.source["url"] + "#notes"
        self.check(releases("1.0"))
        self.assertNotIn("verification", self.prior)

    def test_replacing_disputed_endpoint_requires_fresh_confirmation(self):
        self.check(releases("2.0"), releases("1.0"))
        self.backup["url"] += "/new"
        self.check(releases("2.0"), releases("2.0"), day=2)
        self.assertNotIn("conflicting_sources", self.prior)
        self.assertEqual(self.prior["verification"], "confirmed")

    def test_date_enrichment_cannot_bypass_conflict_check(self):
        self.source = {"type": "sony_cscs", "mdl": "TEST", "url": "https://alphauniverse.com/firmware/",
                       "fallback_source": {"type": "sony_cscs", "mdl": "TEST"}}
        self.check([release("2.0", "", "")], releases("1.0"))
        self.assertEqual(self.prior["verification"], "conflict")
        self.check([release("2.0", "", "")], releases("2.0"), day=2)
        self.assertEqual(self.prior["verification"], "confirmed")
        self.assertEqual(self.prior["status"], "ok")

    def test_diagnostics_for_missing_unsupported_and_successful_sources(self):
        import io
        from contextlib import redirect_stdout
        with redirect_stdout(io.StringIO()) as log:
            self.assertEqual(scan.process_device("cam", "Camera", None, 1, True)["status"], "missing_source")
            self.assertEqual(scan.process_device("cam", "Camera", {"type": "unknown"}, 1, True)["status"], "error")
            with patch.object(fallback_policy, "sync_device", return_value=releases("1.0")):
                scan.process_device("cam", "Camera", self.source, 1, debug_devices={"cam"})
        self.assertIn("no source configured", log.getvalue())
        self.assertIn("Unsupported source type", log.getvalue())
        self.assertIn("latest=1.0", log.getvalue())

    def test_missing_source_without_debug(self):
        self.assertEqual(scan.process_device("cam", "Camera", None, 1)["status"], "missing_source")

    def test_reordering_backups_does_not_hide_unresolved_conflict(self):
        self.check(releases("1.0"), releases("2.0"))
        self.source.pop("fallback_source")
        self.source["fallback_sources"] = [dict(self.backup, url="https://www.dji.com/new"), self.backup]
        self.check(releases("1.0"), releases("1.0"), day=2)
        self.assertEqual(self.prior["verification"], "confirmed")
        self.assertEqual([s["index"] for s in self.prior["source_health"]], [0, 2])
