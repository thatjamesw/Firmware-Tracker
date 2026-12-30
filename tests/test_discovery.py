import io
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scanning import discovery
from domain.health import build_sync_status
from infrastructure import http as network
from domain import releases as release_rules
from scanning import fallback as fallback_policy
from scanning import scanner as scan
from reporting.summary import format_scan_summary
from sources import apple, dji, tplink


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        network.configure_fetch(0, 0)
        self.addCleanup(network.configure_fetch, 3, 1.5)
        self.sources = {
            "apple_ios": {"type": "apple_support", "kind": "ios", "url": apple.LOOKUP_URL},
            "apple_watchos": {"type": "apple_support", "kind": "watchos", "url": apple.RSS_URL},
            "atomos_ninja_v": {
                "type": "atomos_support", "url": "https://example.com", "model": "Ninja V",
                "fallback_sources": [{
                    "type": "static", "manual_verified_utc": "2026-09-28T10:16:00Z",
                    "release": {"version": "11.19", "released_time": "2026-09-11",
                                "active": True, "release_note": {"en": ""}},
                }],
            },
            "godox_ad400proii": {"type": "godox_listing", "url": "https://example.com/godox/",
                                 "title_contains": "AD400ProII Firmware"},
            "tplink_deco_be65_v2": {"type": "tplink_downloads", "url": "https://example.com/v2/#Firmware",
                                    "model": "Deco BE65", "hardware_version": "V2"},
        }

    def review(self, result, prior=None):
        status = build_sync_status([result], prior)
        with patch.object(network.ScanClient, "_download", side_effect=AssertionError("unexpected network call")) as request:
            findings = discovery.review_scan([result], status, prior or {}, {"device": "Camera"})
            request.assert_not_called()
        return status, "; ".join(findings.get("device", []))

    def test_primary_failure_survives_multiple_fallbacks(self):
        source = {"type": "apple_support", "fallback_sources": [{"type": "apple_support"}] * 2}
        release = release_rules.make_release_candidate(version="1.2", released_time="2026-01-01", note="",
                                                evidence_type="test", evidence_text="1.2", source_url="https://example.com")
        with patch.object(fallback_policy, "sync_device", side_effect=[TimeoutError("timeout <1>"), [], [release]]):
            result = scan.process_device("device", "Camera", source, 1)
        status, message = self.review(result)
        self.assertIn("Fallback 2", message)
        self.assertIn("primary transient_error: timeout <1>", message)
        self.assertIn("fallback 1 no_entries", message)
        self.assertEqual(status["issues"], [])
        metrics = {"discovery": {"device": [message]}, "fetch": network.current_client().fetch_metrics(), "elapsed_seconds": 1}
        self.assertIn("timeout &lt;1&gt;", format_scan_summary(status, [], metrics, {}))

    def test_manual_reminder_boundaries(self):
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        for days, label in [(29, "Recently verified"), (30, "Review recommended"),
                            (60, "Review overdue"), (90, "Attention required"), (-1, "future")]:
            stamp = (now - timedelta(days=days)).isoformat()
            self.assertIn(label, discovery.manual_review(stamp, now.isoformat()))
        self.assertIn("Review required", discovery.manual_review("", now.isoformat()))

    def test_manual_fallback_preserves_last_live_check(self):
        source = self.sources["atomos_ninja_v"]
        with patch("sources.atomos.fetch_bytes", side_effect=RuntimeError("HTTP 403")):
            result = scan.process_device("device", "Camera", source, 1)
        status, message = self.review(result, {"device_health": {"device": {"last_success_utc": "prior"}}})
        self.assertIn("HTTP 403", message)
        self.assertIn("manual check", message)
        self.assertEqual(status["device_health"]["device"]["last_success_utc"], "prior")

    def test_apple_cross_check_is_cache_only_and_never_promotes_a_release(self):
        assets = {"PublicAssetSets": {"iOS": [
            {"SupportedDevices": ["iPhone1,1"], "ProductVersion": "27.1", "PostingDate": "2026-01-01"}]}}
        source = self.sources["apple_ios"]
        for version, label in [("27.1", "Corroborated"), ("27.2", "Conflict"), ("27.2 beta", "unavailable")]:
            network.configure_fetch(0, 0)
            feed = (f"<rss><channel><item><title>iOS {version} (24A1)</title>"
                    "<pubDate>Mon, 14 Dec 2026 10:00:00 PST</pubDate></item></channel></rss>")
            with patch.object(network.urllib.request, "urlopen", side_effect=[
                io.BytesIO(json.dumps(assets).encode()), io.BytesIO(feed.encode())
            ]):
                result = scan.process_device("device", "Camera", source, 1)
                self.assertIn("unavailable", self.review(result)[1])
                network.fetch_bytes(apple.RSS_URL, 1)
            self.assertIn(label, self.review(result)[1])
            self.assertEqual(result["releases"][0]["version"], "27.1")
            self.assertEqual(network.current_client().fetch_metrics()["requests"], 2)

    def test_apple_build_difference_is_diagnostic(self):
        catalogue = {"PublicAssetSets": {"iOS": [{"ProductVersion": "27.1", "Build": "24A2",
                     "SupportedDevices": ["iPhone1,1"], "PostingDate": "2026-01-01"}]}}
        rss = (b"<rss><channel><item><title>iOS 27.1 (24A1)</title>"
               b"<pubDate>Mon, 14 Dec 2026 10:00:00 PST</pubDate></item></channel></rss>")
        with patch.object(apple, "cached_response", side_effect=[json.dumps(catalogue).encode(), rss]):
            message = apple.compare_cached_feeds(self.sources["apple_ios"])
        self.assertIn("builds differ: catalogue 24A2, RSS 24A1", message)

    def test_unparseable_second_feed_is_advisory(self):
        with patch.object(apple, "cached_response", return_value=b"bad"):
            status, message = self.review({"device_id": "device", "vendor": "apple", "status": "ok",
                                           "used_source": self.sources["apple_watchos"]})
        self.assertIn("unavailable", message)
        self.assertFalse(status["issues"])

    def godox_scan(self, href, prior=None, version="1.21"):
        network.configure_fetch(0, 0)
        body = f'''<div class="item"><div class="tit">AD400ProII Firmware <span>V{version}</span></div>
        <a class="download" href="{href}">File</a></div>
        <a href="/AD400ProIII_V9.1.zip">Other product</a>'''
        with patch.object(network.urllib.request, "urlopen", return_value=io.BytesIO(body.encode())):
            result = scan.process_device("device", "Camera", self.sources["godox_ad400proii"], 1)
        self.assertEqual(result["releases"][0]["version"], version)
        return self.review(result, prior)

    def test_fingerprint_ignores_tokens_and_unrelated_models_but_catches_replaced_file(self):
        first, message = self.godox_scan("/AD400ProII_V1.21.zip?token=abc")
        self.assertFalse(message)
        second, message = self.godox_scan("/AD400ProII_V1.21.zip?token=xyz", first)
        self.assertFalse(message)
        changed, message = self.godox_scan("/new/AD400ProII_V1.21.zip", second)
        self.assertIn("evidence changed", message)
        _, message = self.godox_scan("/AD400ProII_V1.22.zip", changed, version="1.22")
        self.assertFalse(message)
        _, message = self.godox_scan("/AD400ProII_V1.23.zip", changed)
        self.assertIn("Conflict: download 1.23, parsed 1.21", message)

    def test_unparsed_file_reports_candidate_and_preserves_good_baseline(self):
        prior, _ = self.godox_scan("/AD400ProII_V1.21.zip")
        network.configure_fetch(0, 0)
        source = dict(self.sources["godox_ad400proii"], page_count=1)
        with patch.object(network.urllib.request, "urlopen", return_value=io.BytesIO(
                b'<a href="/AD400ProII_V1.30.zip">Redesigned firmware page</a>')):
            result = scan.process_device("device", "Camera", source, 1)
        status, message = self.review(result, prior)
        self.assertIn("download suggests 1.30", message)
        self.assertEqual(status["device_health"]["device"]["firmware_fingerprint"],
                         prior["device_health"]["device"]["firmware_fingerprint"])

    def test_changed_heading_without_download_is_flagged_even_if_markup_breaks(self):
        prior, _ = self.godox_scan("/AD400ProII_V1.21.zip")
        network.configure_fetch(0, 0)
        with patch.object(network.urllib.request, "urlopen", return_value=io.BytesIO(
                b'<h3>AD400ProII Firmware V1.31</h3>')):
            result = scan.process_device("device", "Camera", self.sources["godox_ad400proii"], 1)
        self.assertIn("evidence changed", self.review(result, prior)[1])

    def test_tplink_filters_hardware_and_compares_build_numbers(self):
        html = b'''<a href="/Deco%20BE65(EU)_V1_2.1.0_Build_26121201.zip">V1</a>
        <a href="/Deco%20BE65(EU)_V2_1.3.6_Build_26111813.zip">V2</a>
        <p>Deco BE65(EU)_V2_1.3.6 Build 26111812</p>'''
        with patch.object(network.urllib.request, "urlopen", return_value=io.BytesIO(html)):
            result = scan.process_device("device", "Camera", self.sources["tplink_deco_be65_v2"], 1)
        self.assertIn("Conflict: download 1.3.6 Build 26111813, parsed 1.3.6 Build 26111812", self.review(result)[1])

    def test_tplink_short_build_is_compared_only_to_date_prefix(self):
        html = b"""<a href="/Deco_1.3.6_261118.zip">New</a>
        <a href="/Deco%20BE65_V2_1.3.5_260717.zip">Old</a>
        <p>Deco BE65(EU)_V2_1.3.6 Build 26111812</p>"""
        with patch.object(network.urllib.request, "urlopen", return_value=io.BytesIO(html)):
            result = scan.process_device("device", "Camera", self.sources["tplink_deco_be65_v2"], 1)
        status, message = self.review(result)
        self.assertFalse(message)
        self.assertIn("firmware_fingerprint", status["device_health"]["device"])
        with patch.object(tplink, "cached_response", return_value=html.replace(b"261118.zip", b"261121.zip")):
            self.assertIn("Conflict: download 1.3.6 Build 261121", self.review(result, status)[1])

    def test_dji_release_note_links_are_model_scoped(self):
        source = {"type": "dji_downloads", "url": "https://example.com", "model": "Mini 5 Pro"}
        html = b'''<a href="/DJI_Mini_5_Pro_Release_Notes_v01.02.0030.pdf?token=1">PDF</a>
        <a href="/DJI_Avata_2_Release_Notes_v99.99.99.pdf">PDF</a>'''
        with patch.object(dji, "cached_response", return_value=html):
            paths, versions = dji.download_evidence(source, "Camera", {})
        self.assertEqual(versions, {"01.02.0030"})
        self.assertEqual(paths, {"/DJI_Mini_5_Pro_Release_Notes_v01.02.0030.pdf"})
