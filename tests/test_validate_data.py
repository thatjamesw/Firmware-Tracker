import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_data import SCHEMA, validate_payload_schema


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
                       {"fallback_source": self.source, "fallback_sources": [self.source]},
                       {"fallback_sources": []}, {"fallback_source": {"type": "sony_cscs"}}):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                self.data["sources"]["device_sources"]["mini"] = self.source | fields
                validate_payload_schema(self.data)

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
