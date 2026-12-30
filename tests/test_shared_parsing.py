import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from infrastructure.http import ScanClient, parse_once
from sources import apple, macos, sony

FIXTURES = Path(__file__).parent / "fixtures"


class SharedParsingTests(unittest.TestCase):
    def test_parallel_devices_share_one_download_and_parse_but_filter_independently(self):
        cases = [
            ("shared-sony.html", sony, "sony_catalogue", sony.sync_alpha_universe,
             {"type": "sony_cscs"}, "mdl", ["SEL70200GM2", "SEL70200GM"], ["04", "06"]),
            ("shared-epson.html", macos, "epson_catalogue", macos.sync_epson,
             {"type": "epson_downloads", "url": "https://www.epson.eu/test", "os": "macOS Golden Gate 27"},
             "kind", ["Driver", "EPSON Scan 2"], ["13.51", "6.7.84.0"]),
            ("shared-apple.json", apple.json, "loads", apple.sync_apple_support,
             {"type": "apple_support", "url": apple.LOOKUP_URL}, "kind", ["ios", "watchos"], ["27.1", "27.2"]),
            ("shared-apple.xml", apple.ElementTree, "fromstring", apple.sync_apple_support,
             {"type": "apple_support", "url": apple.RSS_URL}, "kind", ["ios", "watchos"], ["27.1", "27.2"]),
        ]
        for fixture, module, name, sync, source, field, values, versions in cases:
            client = ScanClient()
            client._download = Mock(return_value=(FIXTURES / fixture).read_bytes())
            with self.subTest(fixture=fixture), patch.object(module, name, wraps=getattr(module, name)) as parse:
                with client.worker_pool(4) as pool:
                    results = list(pool.map(lambda value: sync({**source, field: value}, 1), values * 4))
                self.assertEqual([rows[0]["version"] for rows in results], versions * 4)
                client._download.assert_called_once()
                parse.assert_called_once()

    def test_reuse_is_scoped_to_one_scan_parser_and_response(self):
        parse = Mock(side_effect=bytes.upper)
        with ScanClient().bound():
            self.assertEqual(parse_once(parse, b"a"), b"A")
            self.assertEqual(parse_once(parse, b"a"), b"A")
            self.assertEqual(parse_once(parse, b"b"), b"B")
            self.assertEqual(parse_once(bytes.lower, b"a"), b"a")
            self.assertEqual(parse.call_count, 2)
        with ScanClient().bound():
            self.assertEqual(parse_once(parse, b"a"), b"A")
            self.assertEqual(parse.call_count, 3)

    def test_failed_decode_does_not_poison_cache(self):
        parser = Mock(side_effect=[ValueError("bad listing"), []])
        with ScanClient().bound():
            with self.assertRaises(ValueError):
                parse_once(parser, b"data")
            self.assertEqual(parse_once(parser, b"data"), [])
            self.assertEqual(parse_once(parser, b"data"), [])
            self.assertEqual(parser.call_count, 2)
