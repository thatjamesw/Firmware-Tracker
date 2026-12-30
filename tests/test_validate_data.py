import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from infrastructure.validation import SCHEMA, validate_payload_schema, validate_data, parse_data
from domain.health import build_sync_status


class DataTests(unittest.TestCase):
    def setUp(self):
        self.source = {"type": "dji_downloads", "url": "https://www.dji.com/test"}
        self.release = {"version": "1.0", "released_time": "", "active": True, "release_note": {"en": ""}}
        self.data = {
            "categories": {"drones": {"title": "Drones", "devices": {"mini": "Mini"}}},
            "sources": {"device_sources": {"mini": self.source}},
            "firmware_index": {"mini": {"releases": [self.release]}},
        }

    def test_schema_and_unknown_release_date(self):
        Draft202012Validator.check_schema(SCHEMA)
        validate_payload_schema(self.data)

    def test_source_fields_and_fallbacks(self):
        for fields in ({"allow_regresion": True}, {"url": "broken"}, {"url": "http://www.dji.com"},
                       {"manual_verified_utc": "2026-02-31T12:15:00Z"},
                       {"fallback_source": self.source}, {"treat_404_as_empty": True},
                       {"fallback_sources": []}, {"fallback_sources": [{"type": "sony_cscs"}]}):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                self.data["sources"]["device_sources"]["mini"] = self.source | fields
                validate_payload_schema(self.data)

    def test_backup_order_is_preserved_and_nested_backups_are_rejected(self):
        backups = [dict(self.source, url=f"https://www.dji.com/{i}") for i in (2, 1)]
        self.source["fallback_sources"] = backups
        validate_data(self.data)
        self.assertTrue(self.source["fallback_sources"][0]["url"].endswith("/2"))
        backups[0]["fallback_sources"] = [backups[1]]
        with self.assertRaisesRegex(ValueError, "Nested fallbacks"):
            validate_data(self.data)

    def test_release_fields(self):
        for fields in ({"version": " "}, {"released_time": "2026-02-31"},
                       {"confidence": 25}, {"evidence": False}, {"evidence": {"type": "pdf"}}):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                self.data["firmware_index"]["mini"]["releases"] = [self.release | fields]
                validate_payload_schema(self.data)

    def test_invalid_health(self):
        self.data["sources"]["sync_status"] = "broken"
        with self.assertRaises(ValidationError):
            validate_payload_schema(self.data)

    def test_strict_json(self):
        for text in ('{"mini":1,"mini":2}', '{"value":NaN}'):
            with self.assertRaises(ValueError):
                parse_data(text)

    def test_duplicate_device_and_missing_source(self):
        self.data["categories"]["other"] = self.data["categories"]["drones"]
        with self.assertRaisesRegex(ValueError, "multiple categories"):
            validate_data(self.data)
        del self.data["categories"]["other"]
        self.data["sources"]["device_sources"].clear()
        with self.assertRaisesRegex(ValueError, "mismatch"):
            validate_data(self.data)

    def test_untracked_and_duplicate_releases(self):
        index = self.data["firmware_index"]
        index["other"] = index["mini"]
        with self.assertRaisesRegex(ValueError, "Untracked firmware"):
            validate_data(self.data)
        del index["other"]
        index["mini"]["releases"].append(self.release | {"active": False})
        with self.assertRaisesRegex(ValueError, "duplicate firmware"):
            validate_data(self.data)

    def test_invalid_fallback(self):
        self.source["fallback_sources"] = [self.source | {"url": "https://dji.com.example.org/test"}]
        with self.assertRaisesRegex(ValueError, "domain"):
            validate_data(self.data)

    def test_stale_health_counts(self):
        status = build_sync_status([{"device_id": "mini", "vendor": "dji", "status": "ok"}])
        self.data["sources"]["sync_status"] = status
        validate_data(self.data)
        status["health_counts"]["ok"] = 2
        with self.assertRaisesRegex(ValueError, "health_counts"):
            validate_data(self.data)

    def test_sync_report_distinguishes_history_and_version_changes(self):
        from copy import deepcopy
        from reporting.sync_report import render_report

        self.data["sources"]["sync_status"] = build_sync_status(
            [{"device_id": "mini", "vendor": "dji", "status": "ok"}])
        before = deepcopy(self.data)
        self.release["released_time"] = "2026-03-10"
        report = render_report(before, self.data, {"mini": ["<bad> | @name"]})
        self.assertIn("History or metadata only", report)
        self.assertNotIn("<bad>", report)
        self.assertNotIn("@name", report)
        self.release["version"] = "2.0"
        report = render_report(before, self.data, {})
        self.assertIn("<code>1.0</code> | <code>2.0</code>", report)
        self.assertNotIn("History or metadata", report)

    def test_fast_ci_requires_reproducible_assets_and_health_only_diff(self):
        from copy import deepcopy
        from check_changes import ALLOWED, health_only
        from generate_index import SUMMARY_FILE, render_assets

        self.data["sources"]["sync_status"] = build_sync_status(
            [{"device_id": "mini", "vendor": "dji", "status": "ok"}])
        before = deepcopy(self.data)
        before["sources"]["sync_status"]["last_run_utc"] = "2026-01-01T00:00:00Z"
        files = {path: text.encode() for path, text in render_assets(self.data).items()}
        self.assertTrue(health_only(ALLOWED, before, self.data, files.get))
        self.assertFalse(health_only(ALLOWED | {"scripts/test.py"}, before, self.data, files.get))
        files[SUMMARY_FILE] += b"extra"
        self.assertFalse(health_only(ALLOWED, before, self.data, files.get))
        self.release["version"] = "2"
        files = {path: text.encode() for path, text in render_assets(self.data).items()}
        self.assertFalse(health_only(ALLOWED, before, self.data, files.get))
