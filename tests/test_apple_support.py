import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

from sources import apple


class AppleSupportTests(unittest.TestCase):
    def test_homepod_uses_latest_heading_without_article_date_or_old_history(self) -> None:
        html = b'<h1>HomePod</h1><p>Software version 99.0</p><h2>HomePod Software Version 27.2</h2><p>Updates</p><h2>HomePod Software Version 27</h2><p>Published Date: November 12, 2026</p>'
        source = {"type": "apple_support", "kind": "homepod", "url": "https://support.apple.com/en-us/108045"}
        with mock.patch.object(apple, "fetch_bytes", return_value=html):
            releases = apple.sync_apple_support(source, timeout=5)
        self.assertEqual([r["version"] for r in releases], ["27.2"])
        self.assertEqual(releases[0]["released_time"], "")
        with mock.patch.object(apple, "fetch_bytes", return_value=b'<h1>HomePod</h1>'):
            self.assertEqual(apple.sync_apple_support(source, timeout=5), [])

    def test_apple_ios_parser_extracts_latest_and_release_date(self) -> None:
        html = (FIXTURES_DIR / "apple_100100.html").read_text(encoding="utf-8")
        with mock.patch.object(apple, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = apple.sync_apple_support(
                {"url": "https://support.apple.com/en-us/100100", "kind": "ios"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "26.3.1")
        self.assertEqual(releases[0]["released_time"], "2026-03-04")

    def test_apple_ios_parser_handles_split_ios_ipados_latest_phrase(self) -> None:
        html = """
        <p>
          The latest version of iOS is 26.5.1 for iPhone 17 (all models)
          and iPhone Air, and 26.5 for iPhone 11 through iPhone 16e.
          The latest version of iPadOS is 26.5.
        </p>
        <table>
          <tr>
            <td><p class="gb-paragraph">iOS 26.5.1</p></td>
            <td><p class="gb-paragraph">iPhone 17 (all models) and iPhone Air</p></td>
            <td><p class="gb-paragraph">01 Jun 2026</p></td>
          </tr>
          <tr>
            <td><p class="gb-paragraph">iOS 26.5 and iPadOS 26.5</p></td>
            <td><p class="gb-paragraph">iPhone 11 and later</p></td>
            <td><p class="gb-paragraph">11 May 2026</p></td>
          </tr>
        </table>
        """
        with mock.patch.object(apple, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = apple.sync_apple_support(
                {"url": "https://support.apple.com/en-us/100100", "kind": "ios"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "26.5.1")
        self.assertEqual(releases[0]["released_time"], "2026-06-01")

    def test_apple_ios_parser_falls_back_to_security_release_table(self) -> None:
        html = """
        <table>
          <tr>
            <td><p class="gb-paragraph">iOS 26.5.1</p></td>
            <td><p class="gb-paragraph">iPhone 17 (all models) and iPhone Air</p></td>
            <td><p class="gb-paragraph">01 Jun 2026</p></td>
          </tr>
          <tr>
            <td><p class="gb-paragraph">iOS 26.5 and iPadOS 26.5</p></td>
            <td><p class="gb-paragraph">iPhone 11 and later</p></td>
            <td><p class="gb-paragraph">11 May 2026</p></td>
          </tr>
        </table>
        """
        with mock.patch.object(apple, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = apple.sync_apple_support(
                {"url": "https://support.apple.com/en-us/100100", "kind": "ios"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "26.5.1")
        self.assertEqual(releases[0]["released_time"], "2026-06-01")
        self.assertEqual(releases[0]["evidence"]["type"], "apple_security_release_table")

    def test_apple_ios_parser_does_not_use_published_date_by_default(self) -> None:
        html = """
        <p>The latest version of iOS and iPadOS is 26.3.1.</p>
        <span>Published Date:</span>&nbsp;<time>March 17, 2026</time>
        """
        with mock.patch.object(apple, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = apple.sync_apple_support(
                {"url": "https://support.apple.com/en-us/100100", "kind": "ios"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "26.3.1")
        self.assertEqual(releases[0]["released_time"], "")

    def test_apple_macos_parser_extracts_latest_and_release_date(self) -> None:
        html = """
        <p>The latest version of macOS is 26.3.1.</p>
        <table>
          <tr>
            <td><p class="gb-paragraph">macOS Tahoe 26.3.1</p></td>
            <td><p class="gb-paragraph">macOS Tahoe</p></td>
            <td><p class="gb-paragraph">04 Mar 2026</p></td>
          </tr>
        </table>
        """
        with mock.patch.object(apple, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = apple.sync_apple_support(
                {"url": "https://support.apple.com/en-us/100100", "kind": "macos"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "26.3.1")
        self.assertEqual(releases[0]["released_time"], "2026-03-04")

    def test_apple_macos_parser_handles_multiword_release_names(self) -> None:
        table = """
        <table>
          <tr><td>macOS Golden Gate 27.2</td><td>macOS Golden Gate</td><td>26 Oct 2026</td></tr>
          <tr><td>macOS Tahoe 26.7.2</td><td>macOS Tahoe</td><td>26 Oct 2026</td></tr>
        </table>
        """
        for latest_phrase in ("<p>The latest version of macOS is 27.2.</p>", ""):
            with self.subTest(latest_phrase=latest_phrase):
                with mock.patch.object(apple, "fetch_bytes", return_value=(latest_phrase + table).encode()):
                    releases = apple.sync_apple_support(
                        {"url": "https://support.apple.com/en-us/100100", "kind": "macos"}, timeout=5
                    )
                self.assertEqual(releases[0]["version"], "27.2")
                self.assertEqual(releases[0]["released_time"], "2026-10-26")

    def test_apple_watchos_parser_extracts_latest_and_release_date(self) -> None:
        html = (FIXTURES_DIR / "apple_100100.html").read_text(encoding="utf-8")
        with mock.patch.object(apple, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = apple.sync_apple_support(
                {"url": "https://support.apple.com/en-us/100100", "kind": "watchos"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "26.3")
        self.assertEqual(releases[0]["released_time"], "2026-02-11")

    def test_apple_watchos_parser_does_not_prefix_match_patch_version_row(self) -> None:
        html = """
        <p>The latest version of watchOS is 26.3.</p>
        <table>
          <tr>
            <td><p class="gb-paragraph">watchOS 26.3.1</p></td>
            <td><p class="gb-paragraph">Apple Watch</p></td>
            <td><p class="gb-paragraph">17 Mar 2026</p></td>
          </tr>
          <tr>
            <td><p class="gb-paragraph">watchOS 26.3</p></td>
            <td><p class="gb-paragraph">Apple Watch</p></td>
            <td><p class="gb-paragraph">11 Feb 2026</p></td>
          </tr>
        </table>
        """
        with mock.patch.object(apple, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = apple.sync_apple_support(
                {"url": "https://support.apple.com/en-us/100100", "kind": "watchos"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "26.3")
        self.assertEqual(releases[0]["released_time"], "2026-02-11")

    def test_apple_ios_parser_can_fallback_to_published_date_when_enabled(self) -> None:
        html = """
        <p>The latest version of iOS and iPadOS is 26.3.1.</p>
        <span>Published Date:</span>&nbsp;<time>March 17, 2026</time>
        """
        with mock.patch.object(apple, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = apple.sync_apple_support(
                {
                    "url": "https://support.apple.com/en-us/100100",
                    "kind": "ios",
                    "fallback_to_published_date": True,
                },
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "26.3.1")
        self.assertEqual(releases[0]["released_time"], "2026-03-17")

    def test_apple_airpods_parser_extracts_latest_and_published_date(self) -> None:
        html = (FIXTURES_DIR / "apple_106340.html").read_text(encoding="utf-8")
        with mock.patch.object(apple, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = apple.sync_apple_support(
                {"url": "https://support.apple.com/106340", "kind": "airpods", "model": "AirPods Pro 3"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "8B34")
        self.assertEqual(releases[0]["released_time"], "2026-01-13")
