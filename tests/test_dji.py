import urllib.error
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sources import dji
from tests.release_fixture import release


class DJITests(unittest.TestCase):
    def test_dji_parser_falls_back_when_first_pdf_404s(self) -> None:
        html = """
        <li class="groups-download-item">
          <div class="groups-item-name">DJI Mini 5 Pro - Release Notes</div>
          <a href="https://example.com/RN/rn-404.pdf" class="download-file">Download</a>
        </li>
        <li class="groups-download-item">
          <div class="groups-item-name">DJI Mini 5 Pro - Release Notes</div>
          <a href="https://example.com/RN/rn-good.pdf" class="download-file">Download</a>
        </li>
        """

        calls: list[str] = []

        def fake_fetch(url: str, timeout: int) -> bytes:
            calls.append(url)
            if url == "https://www.dji.com/mini-5-pro/downloads":
                return html.encode("utf-8")
            if url == "https://example.com/RN/rn-404.pdf":
                raise RuntimeError("HTTP Error 404: Not Found")
            if url == "https://example.com/RN/rn-good.pdf":
                return b"%PDF-test%"
            raise RuntimeError(f"Unexpected URL: {url}")

        with (
            patch.object(dji, "fetch_bytes", side_effect=fake_fetch),
            patch.object(dji, "parse_dji_release_pdf", return_value=[release('01.00.0500', '2026-03-01', 'Test')]),
        ):
            releases = dji.sync_dji_downloads(
                "Mini 5 Pro",
                {"url": "https://www.dji.com/mini-5-pro/downloads"},
                timeout=5,
            )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "01.00.0500")
        self.assertIn("https://example.com/RN/rn-404.pdf", calls)
        self.assertIn("https://example.com/RN/rn-good.pdf", calls)

    def test_dji_release_pdf_parses_single_digit_month_date(self) -> None:
        class FakePage:
            def __init__(self, text: str) -> None:
                self.text = text

            def extract_text(self) -> str:
                return self.text

        class FakeReader:
            def __init__(self, _stream: object) -> None:
                self.pages = [
                    FakePage(
                        """
                        DJI Mini 5 Pro Release Notes
                        Date: 2026.4.25
                        Aircraft Firmware: v01.00.0600
                        Remote Controller Firmware: v01.00.0600 (DJI RC Pro 2)
                        What's New
                        • Fixed some known issues.
                        Notes:
                        • Camera settings will be reset after firmware update.

                        Date: 2025.12.10
                        Aircraft Firmware: v01.00.0400
                        What's New
                        • Added support for the propeller guard.
                        """
                    )
                ]

        with patch.object(dji, "PdfReader", FakeReader):
            releases = dji.parse_dji_release_pdf(b"%PDF-test%", "Mini 5 Pro")

        self.assertEqual(releases[0]["version"], "01.00.0600")
        self.assertEqual(releases[0]["released_time"], "2026-04-25")
        self.assertEqual(releases[1]["version"], "01.00.0400")
        self.assertEqual(releases[1]["released_time"], "2025-12-10")

    def test_dji_parser_returns_empty_when_all_pdf_links_404(self) -> None:
        html = """
        <li class="groups-download-item">
          <div class="groups-item-name">DJI Mini 5 Pro - Release Notes</div>
          <a href="https://example.com/RN/rn-404-a.pdf" class="download-file">Download</a>
        </li>
        <li class="groups-download-item">
          <div class="groups-item-name">DJI Mini 5 Pro - Release Notes</div>
          <a href="https://example.com/RN/rn-404-b.pdf" class="download-file">Download</a>
        </li>
        """

        def fake_fetch(url: str, timeout: int) -> bytes:
            _ = timeout
            if url == "https://www.dji.com/mini-5-pro/downloads":
                return html.encode("utf-8")
            if "rn-404" in url:
                error = urllib.error.HTTPError(
                    url=url,
                    code=404,
                    msg="Not Found",
                    hdrs=None,
                    fp=io.BytesIO(b"not found"),
                )
                self.addCleanup(error.close)
                raise error
            raise RuntimeError(f"Unexpected URL: {url}")

        with (
            patch.object(dji, "fetch_bytes", side_effect=fake_fetch),
            patch.object(dji, "parse_dji_release_pdf", return_value=[]),
        ):
            releases = dji.sync_dji_downloads(
                "Mini 5 Pro",
                {"url": "https://www.dji.com/mini-5-pro/downloads"},
                timeout=5,
            )

        self.assertEqual(releases, [])

    def test_dji_parser_raises_non_404_when_mixed_failures(self) -> None:
        html = """
        <li class="groups-download-item">
          <div class="groups-item-name">DJI Mini 5 Pro - Release Notes</div>
          <a href="https://example.com/RN/rn-timeout.pdf" class="download-file">Download</a>
        </li>
        <li class="groups-download-item">
          <div class="groups-item-name">DJI Mini 5 Pro - Release Notes</div>
          <a href="https://example.com/RN/rn-404.pdf" class="download-file">Download</a>
        </li>
        """

        def fake_fetch(url: str, timeout: int) -> bytes:
            _ = timeout
            if url == "https://www.dji.com/mini-5-pro/downloads":
                return html.encode("utf-8")
            if url.endswith("rn-timeout.pdf"):
                raise TimeoutError("timed out")
            if url.endswith("rn-404.pdf"):
                error = urllib.error.HTTPError(
                    url=url,
                    code=404,
                    msg="Not Found",
                    hdrs=None,
                    fp=io.BytesIO(b"not found"),
                )
                self.addCleanup(error.close)
                raise error
            raise RuntimeError(f"Unexpected URL: {url}")

        with (
            patch.object(dji, "fetch_bytes", side_effect=fake_fetch),
            patch.object(dji, "parse_dji_release_pdf", return_value=[]),
        ):
            with self.assertRaises(TimeoutError):
                dji.sync_dji_downloads(
                    "Mini 5 Pro",
                    {"url": "https://www.dji.com/mini-5-pro/downloads"},
                    timeout=5,
                )
