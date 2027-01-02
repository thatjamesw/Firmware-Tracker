import urllib.error
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from domain import releases as release_rules
from domain.decisions import should_fail_on_source_regression
from infrastructure.validation import validate_data
from scanning import fallback as fallback_policy
from scanning import scanner
from tests.release_fixture import release


class ScanTests(unittest.TestCase):
    def test_devices_json_conforms_to_schema(self) -> None:
        payload = json.loads((ROOT / "data" / "devices.json").read_text(encoding="utf-8"))
        validate_data(payload)

    def test_calibrite_empty_primary_uses_regional_mac_download(self) -> None:
        payload = json.loads((ROOT / "data" / "devices.json").read_text(encoding="utf-8"))
        source = payload["sources"]["device_sources"]["calibrite_profiler"]
        page = b"""
            <div class="dLoad">
              <div class="dlInfo"><p>Calibrite PROFILER</p><p>28/09/2026</p></div>
              <a href="/calibrite-PROFILER-3.1.3.dmg?download=1">Mac</a>
              <a href="/calibrite-PROFILER-Setup-4.0.0.exe">Windows</a>
            </div>
            <div class="dLoad">
              <div class="dlInfo"><p>12/05/2026</p></div>
              <a href="/calibrite-PROFILER-3.1.0.dmg">Mac</a>
            </div>
        """
        with mock.patch("sources.macos.fetch_bytes", side_effect=[b"<html></html>", page]) as fetch:
            result = scanner.process_device("calibrite_profiler", "Calibrite PROFILER", source, timeout=5)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["used_source_index"], 1)
        self.assertEqual(fetch.call_args.args[0], "https://calibrite.com/uk/software-downloads/")
        latest = result["releases"][0]
        self.assertEqual((latest["version"], latest["released_time"]), ("3.1.3", "2026-09-28"))
        self.assertEqual(latest["evidence"]["source_url"], fetch.call_args.args[0])

    def test_process_device_uses_fallback_source(self) -> None:
        def fake_sync(device_name: str, source: dict[str, str], timeout: int):
            _ = device_name, timeout
            if source.get("url") == "https://primary.example":
                raise RuntimeError("primary failed")
            if source.get("url") == "https://fallback.example":
                return [release('9.9.9', '2026-03-06', 'fallback')]
            return []

        with mock.patch.object(fallback_policy, "sync_device", side_effect=fake_sync):
            result = scanner.process_device(
                "dev1",
                "Device 1",
                {
                    "type": "apple_support",
                    "url": "https://primary.example",
                    "fallback_sources": [{"type": "apple_support", "url": "https://fallback.example"}],
                },
                timeout=5,
            )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["used_source_index"], 1)
        self.assertEqual(result["releases"][0]["version"], "9.9.9")

    def test_process_device_tries_fallback_after_primary_ok_empty(self) -> None:
        def fake_sync(device_name: str, source: dict[str, str], timeout: int):
            _ = device_name, timeout
            if source.get("url") == "https://primary-empty.example":
                return []
            if source.get("url") == "https://fallback-good.example":
                return [release('3.1.4', '2026-03-06', 'fallback good')]
            return []

        with mock.patch.object(fallback_policy, "sync_device", side_effect=fake_sync):
            result = scanner.process_device(
                "dev2",
                "Device 2",
                {
                    "type": "apple_support",
                    "url": "https://primary-empty.example",
                    "allow_empty": True,
                    "fallback_sources": [{
                        "type": "apple_support",
                        "url": "https://fallback-good.example",
                    }],
                },
                timeout=5,
            )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["used_source_index"], 1)
        self.assertEqual(result["releases"][0]["version"], "3.1.4")

    def test_process_device_supports_fallback_sources_list(self) -> None:
        def fake_sync(device_name: str, source: dict[str, str], timeout: int):
            _ = device_name, timeout
            if source.get("url") == "https://primary.example":
                raise RuntimeError("primary failed")
            if source.get("url") == "https://fallback-a.example":
                return []
            if source.get("url") == "https://fallback-b.example":
                return [release('7.7.7', '2026-03-09', 'fallback list')]
            return []

        with mock.patch.object(fallback_policy, "sync_device", side_effect=fake_sync):
            result = scanner.process_device(
                "dev-list",
                "Device List",
                {
                    "type": "apple_support",
                    "url": "https://primary.example",
                    "fallback_sources": [
                        {"type": "apple_support", "url": "https://fallback-a.example"},
                        {"type": "apple_support", "url": "https://fallback-b.example"},
                    ],
                },
                timeout=5,
            )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["used_source_index"], 2)
        self.assertEqual(result["releases"][0]["version"], "7.7.7")

    def test_process_device_records_404_as_error_and_uses_fallback(self) -> None:
        def fake_sync(device_name: str, source: dict[str, str], timeout: int):
            _ = device_name, timeout
            if source.get("url") == "https://primary-404.example":
                error = urllib.error.HTTPError(
                    url=source["url"],
                    code=404,
                    msg="Not Found",
                    hdrs=None,
                    fp=io.BytesIO(b"not found"),
                )
                self.addCleanup(error.close)
                raise error
            if source.get("url") == "https://fallback-good-2.example":
                return [release('5.0.0', '2026-03-06', 'fallback 2')]
            return []

        with mock.patch.object(fallback_policy, "sync_device", side_effect=fake_sync):
            result = scanner.process_device(
                "dev3",
                "Device 3",
                {
                    "type": "apple_support",
                    "url": "https://primary-404.example",
                    "allow_empty": True,
                    "fallback_sources": [{
                        "type": "apple_support",
                        "url": "https://fallback-good-2.example",
                    }],
                },
                timeout=5,
            )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["used_source_index"], 1)
        self.assertEqual(result["previous_attempts"][0]["status"], "error")
        self.assertEqual(result["releases"][0]["version"], "5.0.0")

    def test_guardrail_honors_allow_regression_on_fallback_source(self) -> None:
        current = [release('2.0.0', '2026-03-01', 'current')]
        incoming_older = [release('1.9.0', '2026-02-10', 'older')]

        accepted_primary, _ = release_rules.should_accept_release_update(
            current,
            incoming_older,
            {"type": "dji_downloads"},
        )
        accepted_fallback, _ = release_rules.should_accept_release_update(
            current,
            incoming_older,
            {"type": "dji_downloads", "allow_regression": True},
        )
        self.assertFalse(accepted_primary)
        self.assertTrue(accepted_fallback)

    def test_strict_regression_does_not_fail_on_vendor_403(self) -> None:
        reasons = (
            "HTTP Error 403: Forbidden",
            "Atomos blocked automated firmware checks (HTTP 403). "
            "Last known firmware is retained; check the official download page manually.",
        )
        for reason in reasons:
            with self.subTest(reason=reason):
                self.assertFalse(should_fail_on_source_regression("error", reason))

    def test_strict_regression_still_fails_parser_regressions(self) -> None:
        self.assertTrue(
            should_fail_on_source_regression(
                "no_entries",
                "no firmware entries parsed",
            )
        )
        self.assertTrue(
            should_fail_on_source_regression(
                "guardrail_rejected",
                "guardrail: parser returned an older latest release date than current stored data",
            )
        )
        self.assertTrue(
            should_fail_on_source_regression(
                "error",
                "parser exploded",
            )
        )
