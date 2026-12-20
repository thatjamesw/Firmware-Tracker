import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

from sources import bambu, atomos, tplink


class VendorParserTests(unittest.TestCase):
    def test_tplink_download_parser_extracts_latest_firmware(self) -> None:
        html = """
        <h2>Firmware</h2>
        Deco BE65(EU)_V2_1.2.0 Build 20250718
        Download
        Published Date: 2025-08-12  Language: Multi-language  File Size: 42.65 MB
        New Features/Enhancements:
        1. Improve security and stability.
        2. Optimized the roaming experience.
        Bug Fixes:
        1.Fixed the bug that the NAT forwarding function does not work for guest wireless clients in some cases.
        Note: This firmware can not be degraded to the previous version.
        Deco BE65(EU)_V2_1.1.7 Build 20250324
        Download
        Published Date: 2025-07-17  Language: Multi-language  File Size: 45.47 MB
        New Features/Enhancements:
        1. Improved the stability and security of the system.
        """
        with mock.patch.object(tplink, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = tplink.sync_tplink_downloads(
                {
                    "type": "tplink_downloads",
                    "url": "https://www.tp-link.com/nordic/support/download/deco-be65/#Firmware",
                    "model": "Deco BE65",
                    "hardware_version": "V2",
                },
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "1.2.0 Build 20250718")
        self.assertEqual(releases[0]["released_time"], "2025-08-12")
        self.assertEqual(releases[0]["evidence"]["type"], "tplink_download_item")
        self.assertIn("Build: 20250718", releases[0]["release_note"]["en"])

    def test_tplink_download_parser_fetches_configured_hardware_version_page(self) -> None:
        html = """
        <h2>Firmware</h2>
        Deco BE65(EU)_V2_1.3.2 Build 26040912
        Download
        Published Date: 2026-05-14  Language: Multi-language  File Size: 46.12 MB
        Modifications and Bug Fixes:
        1. Improved system stability.
        """
        with mock.patch.object(tplink, "fetch_bytes", return_value=html.encode()) as fetch:
            releases = tplink.sync_tplink_downloads(
                {
                    "type": "tplink_downloads",
                    "url": "https://www.tp-link.com/nordic/support/download/deco-be65/#Firmware",
                    "model": "Deco BE65",
                    "hardware_version": "V2",
                },
                timeout=5,
            )

        fetch.assert_called_once_with("https://www.tp-link.com/nordic/support/download/deco-be65/v2/#Firmware", timeout=5)
        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "1.3.2 Build 26040912")
        self.assertEqual(releases[0]["released_time"], "2026-05-14")

    def test_bambu_wiki_parser_extracts_latest(self) -> None:
        html = (FIXTURES_DIR / "bambu_wiki.html").read_text(encoding="utf-8")
        with mock.patch.object(bambu, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = bambu.sync_bambu_wiki(
                {"url": "https://wiki.bambulab.com/en/p1/manual/p1p-firmware-release-history", "series": "P1"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "01.09.01.00")
        self.assertEqual(releases[0]["released_time"], "2026-01-14")

    def test_bambu_wiki_parser_honors_configured_series(self) -> None:
        html = """
        <h2>A1 series Version 01.05.00.00 (20260401)</h2>
        <h2>P1 series Version 01.09.01.00 (20260114)</h2>
        """
        with mock.patch.object(bambu, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = bambu.sync_bambu_wiki(
                {"url": "https://wiki.bambulab.com/en/a1/manual/release-history", "series": "A1"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "01.05.00.00")
        self.assertEqual(releases[0]["released_time"], "2026-04-01")

    def test_atomos_parser_extracts_current(self) -> None:
        html = (FIXTURES_DIR / "atomos_ninjav.html").read_text(encoding="utf-8")
        with mock.patch.object(atomos, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = atomos.sync_atomos_support(
                {"url": "https://www.atomos.com/product-support/", "article_id": "NinjaVArticle"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "11.18.00")
        self.assertEqual(releases[0]["released_time"], "")

    def test_atomos_parser_handles_release_link_without_span(self) -> None:
        html = """
        <div class="support-product-article " id="NinjaVArticle">
          <h2>Current Firmware</h2>
          <p><b>AtomOS 11.19.00</b></p>
          <a href="https://www.atomos.com/wp-content/uploads/2026/04/AtomOS_11.19.00_Release_Notes.html">Download release notes</a>
        </div>
        <div class="support-product-article " id="OtherArticle"></div>
        """
        with mock.patch.object(atomos, "fetch_bytes", return_value=html.encode("utf-8")):
            releases = atomos.sync_atomos_support(
                {"url": "https://www.atomos.com/product-support/", "article_id": "NinjaVArticle"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "11.19.00")
        self.assertEqual(releases[0]["released_time"], "")
