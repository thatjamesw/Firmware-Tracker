import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scanning import scanner as sync
from domain.releases import prepare_release_update
from sources import apple, sony


def asset(version, device):
    return {"ProductVersion": version, "SupportedDevices": [device], "PostingDate": "2026-12-14"}


def catalogue(model, version):
    return json.dumps({"brand": "Sony", "model": model, "firmware": {
        "firmwareVersion": version, "firmwareDate": "05/19/2026",
    }}).encode()


def prior(version, date="2026-12-14"):
    return [{"version": version, "released_time": date, "active": True, "release_note": {"en": "Original notes"}}]


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.sources = json.loads((Path(__file__).parent / "fixtures/parser-sources.json").read_text())

    def check(self, key, current=None):
        return sync.process_device(key, key, self.sources[key], 1, current=current)

    def test_public_assets_filter_hardware_and_pick_highest_stable_branch(self):
        body = json.dumps({
            "PublicAssetSets": {
                "iOS": [asset("30.0", "iPad1,1"), asset("27.4 beta", "iPhone1,1"),
                        asset("27.3", "iPhone1,1"), asset("18.7.12", "iPhone2,1"),
                        asset("28.1", "Watch7,1"), asset("28.2", "AudioAccessory11,1"),
                        asset("29.3", "AudioAccessory5,1")],
                "macOS": [asset("26.7.4", "Mac1,1"), asset("27.10", "Mac2,1"), asset("27.9", "Mac2,1")],
            },
            "AssetSets": {"iOS": [asset("99.0", "iPhone1,1")]},
        }).encode()
        with patch.object(apple, "fetch_bytes", return_value=body):
            for key, version in (("apple_ios", "27.3"), ("apple_macos", "27.10"),
                                 ("homepod_mini_2", "28.2"), ("apple_watchos", "28.1")):
                with self.subTest(key=key):
                    result = self.check(key)
                    self.assertEqual(result["releases"][0]["version"], version)
                    self.assertEqual(result["used_source"]["url"], apple.LOOKUP_URL)

    def test_rss_skips_prereleases_other_platforms_and_old_branches(self):
        items = "".join(f"<item><title>{title}</title><pubDate>Mon, 14 Dec 2026 10:00:00 PST</pubDate></item>"
                        for title in ("watchOS 28.0 beta (25S501a)", "watchOS 28.0 RC (25S99)",
                                      "iOS 29.0 (25C11)", "watchOS 27.3 (24S310)", "watchOS 10.1 (21S1)"))
        with patch.object(apple, "fetch_bytes", return_value=f"<rss><channel>{items}</channel></rss>".encode()):
            result = self.check("apple_watchos")
        self.assertEqual(result["used_source_index"], 0)
        self.assertEqual(result["releases"][0]["version"], "27.3")
        self.assertEqual(result["releases"][0]["released_time"], "2026-12-14")

    def test_stale_lookup_and_broken_rss_reach_support(self):
        stale = json.dumps({"PublicAssetSets": {"iOS": [asset("26.0", "iPhone1,1")]}}).encode()
        article = b"<p>The latest version of iOS is 27.4.</p>"
        with patch.object(apple, "fetch_bytes", side_effect=[stale, b"broken", article]) as fetch:
            result = self.check("apple_ios", prior("27.3"))
        self.assertEqual(fetch.call_args.args[0], "https://support.apple.com/en-us/100100")
        self.assertEqual(result["releases"][0]["version"], "27.4")

    def test_homepod_undated_fallback_keeps_known_date(self):
        current = prior("27.3")
        with patch.object(apple, "fetch_bytes", side_effect=[TimeoutError(), b"<h2>HomePod Software Version 27.3</h2>"]):
            result = self.check("homepod_mini_2", current)
        self.assertEqual(result["used_source_index"], 1)
        ok, _, merged = prepare_release_update(current, result["releases"], result["used_source"])
        self.assertTrue(ok)
        self.assertEqual(merged[0]["released_time"], "2026-12-14")

    def test_airpods_require_both_earbuds_stable_and_apple_confirmation(self):
        row = {"deviceMap": ["AirPodsPro1,3-left", "AirPodsPro1,3-right"], "released": "2026-11-10", "build": "9B47"}
        data = json.dumps([row, dict(row, build="9B51", beta=True), dict(row, build="9C12", rc=True),
                           dict(row, build="9D99", deviceMap=["AirPodsPro1,3-case"])]).encode()
        for build, fallback in (("9B47", False), ("9B50", True)):
            article = f"<p>AirPods Pro 3: {build}</p>".encode()
            with patch.object(apple, "fetch_bytes", side_effect=[data, article, article]):
                result = self.check("airpods_pro_3")
            self.assertEqual(result["used_source_index"], int(fallback))
            self.assertEqual(result["releases"][0]["version"], build)

    def test_airpods_confirmation_accepts_a_list_of_fallbacks(self):
        source = self.sources["airpods_pro_3"]
        article = source.pop("fallback_source")
        source["fallback_sources"] = [article]
        data = json.dumps([{"deviceMap": ["AirPodsPro1,3-left", "AirPodsPro1,3-right"],
                            "released": "2026-11-10", "build": "9B47"}]).encode()
        with patch.object(apple, "fetch_bytes", side_effect=[data, b"AirPods Pro 3: 9B47"]) as fetch:
            result = self.check("airpods_pro_3")
        self.assertEqual(result["used_source_index"], 0)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(fetch.call_args.args[0], article["url"])

    def test_sony_alias_preserves_date_and_notes_without_requesting_cscs(self):
        data = catalogue("SEL70200GM", "06") + catalogue("SEL70200GMII", "04")
        current = prior("04", "2023-12-05")
        with patch.object(sony, "fetch_bytes", return_value=data) as fetch:
            result = self.check("sony_70200gm2", current)
        fetch.assert_called_once_with(sony.ALPHA_URL, timeout=1)
        ok, _, merged = prepare_release_update(current, result["releases"], result["used_source"])
        self.assertTrue(ok)
        self.assertEqual(merged[0]["version"], "04")
        self.assertEqual(merged[0]["released_time"], "2023-12-05")
        self.assertEqual(merged[0]["release_note"], current[0]["release_note"])

    def test_sony_new_release_uses_matching_cscs_date_only(self):
        for backup, expected in ((b", ver: '5.00' 2026-12-16", "2026-12-16"),
                                 (b", ver: '4.00' 2025-10-30", ""), (TimeoutError(), "")):
            with patch.object(sony, "fetch_bytes", side_effect=[catalogue("ILCE-1M2", "5.00"), backup]):
                result = self.check("sony_a1ii", prior("4.00"))
            self.assertEqual(result["releases"][0]["version"], "5.00")
            self.assertEqual(result["releases"][0]["released_time"], expected)

    def test_sony_missing_model_and_conflicts_fall_back_to_cscs(self):
        for data in (catalogue("ILCE-1", "9.00"), catalogue("ILCE-1M2", "8.00") + catalogue("ILCE-1M2", "9.00")):
            with patch.object(sony, "fetch_bytes", side_effect=[data, b", ver: '4.00'"]) as fetch:
                result = self.check("sony_a1ii")
            self.assertIn("cscs/firm/?mdl=ILCE-1M2", fetch.call_args.args[0])
            self.assertEqual(result["releases"][0]["version"], "4.00")

    def test_unpublished_sony_lens_checks_both_sources(self):
        with patch.object(sony, "fetch_bytes", side_effect=[catalogue("SEL1635GM2", ""), "model:'SEL1635GM2' <p>※現在提供されているアップデート情報はありません</p>".encode()]):
            result = self.check("sony_1635gm2")
        self.assertEqual(result["used_source_index"], 1)
        self.assertEqual(result["status"], "ok_empty")

    def test_sony_blank_is_not_a_parser_failure_or_an_authoritative_empty(self):
        source = self.sources["sony_1635gm2"]
        for body, expected in [(catalogue("SEL1635GM2", ""), "not_listed"),
                               (catalogue("OTHER", "02"), "error"),
                               (catalogue("SEL1635GM2", "bad"), "error")]:
            with self.subTest(body=body), patch.object(sony, "fetch_bytes", side_effect=[body, TimeoutError()]):
                result = sync.process_device("lens", "Lens", source, 1, prior_health={})
                primary = result["source_health"][0]
                self.assertEqual(primary["status"], expected)
                self.assertEqual(primary["consecutive_failures"], int(expected == "error"))
                self.assertEqual(result["status"], "transient_error")

    def test_empty_sony_response_requires_matching_model_and_notice(self):
        for body in (b"<html>Unavailable</html>", b"model:'SEL1635GM2'",
                     b"model:'OTHER' No downloads available"):
            with self.subTest(body=body), patch.object(sony, "fetch_bytes", side_effect=[TimeoutError(), body]):
                self.assertEqual(self.check("sony_1635gm2")["status"], "error")
        with patch.object(sony, "fetch_bytes", side_effect=[b"", b"model:'SEL1635GM2' No updates available"]):
            self.assertEqual(self.check("sony_1635gm2", prior("02"))["status"], "guardrail_rejected")

    def test_catalogue_extra_trust_is_verified_and_scoped(self):
        from infrastructure import http as network
        import ssl
        import urllib.error
        import urllib.request
        error = urllib.error.URLError(ssl.SSLCertVerificationError("unknown issuer"))
        with patch.object(urllib.request, "urlopen", side_effect=error), patch.object(urllib.request, "build_opener") as build:
            for url in (apple.RSS_URL, apple.LOOKUP_URL + ".other"):
                with self.assertRaises(urllib.error.URLError):
                    network.current_client()._open_request(urllib.request.Request(url), 1)
            build.assert_not_called()
            network.current_client()._open_request(urllib.request.Request(apple.LOOKUP_URL), 1)
            handler, redirect = build.call_args.args
            self.assertTrue(handler._context.check_hostname)
            self.assertEqual(handler._context.verify_mode, ssl.CERT_REQUIRED)
            self.assertIsNone(redirect.redirect_request(None))
            build.return_value.open.assert_called_once()
