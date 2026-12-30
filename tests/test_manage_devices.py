import copy
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from scanning.management import apply_change, build_source
from sources.registry import infer_type
from sources import atomos


class ManagementTests(unittest.TestCase):
    def setUp(self):
        self.payload = {'sources': {'device_sources': {}}, 'categories': {'cameras': {'title': 'Cameras', 'devices': {}}}, 'firmware_index': {}}
        self.form = {'action': 'add', 'name': 'Osmo Pocket 4P', 'source_url': 'https://www.dji.com/global/downloads/products/osmo-pocket-4p'}
        self.checker = Mock(return_value={'status': 'ok', 'reason': '', 'vendor': 'dji', 'releases': [{'version': '01.01.71.31', 'released_time': '2026-09-03', 'active': True, 'release_note': {'en': ''}}]})

    def test_add_detects_vendor_generates_id_and_checks_source(self):
        original = copy.deepcopy(self.payload)
        updated, report = apply_change(self.payload, self.form, self.checker)
        self.assertEqual(report['device_id'], 'osmo_pocket_4p')
        self.assertEqual(updated['categories']['cameras']['devices']['osmo_pocket_4p'], 'Osmo Pocket 4P')
        self.assertEqual(updated['sources']['device_sources']['osmo_pocket_4p']['model'], 'Osmo Pocket 4P')
        self.assertEqual(self.payload, original)
        self.checker.assert_called_once()

    def test_duplicate_add_rejected(self):
        updated, _ = apply_change(self.payload, self.form, self.checker)
        with self.assertRaisesRegex(ValueError, 'already exists'):
            apply_change(updated, self.form, self.checker)

    def test_update_preserves_source_options_and_history(self):
        updated, _ = apply_change(self.payload, self.form, self.checker)
        updated['sources']['device_sources']['osmo_pocket_4p']['allow_empty'] = True
        self.checker.return_value['releases'][0]['version'] = '01.02.00.00'
        revised, report = apply_change(updated, {'action': 'update', 'device_id': 'osmo_pocket_4p', 'name': 'My Pocket', 'category': 'Travel'}, self.checker)
        self.assertEqual(len(revised['firmware_index']['osmo_pocket_4p']['releases']), 2)
        self.assertTrue(revised['sources']['device_sources']['osmo_pocket_4p']['allow_empty'])
        self.assertEqual(revised['categories']['travel']['devices']['osmo_pocket_4p'], 'My Pocket')

    def test_source_failure_leaves_input_untouched(self):
        before = copy.deepcopy(self.payload)
        self.checker.return_value.update(status='error', reason='Bad PDF')
        with self.assertRaisesRegex(ValueError, 'Source check failed'):
            apply_change(self.payload, self.form, self.checker)
        self.assertEqual(self.payload, before)

    def test_remove_cleans_device_maps_and_does_not_fetch(self):
        updated, _ = apply_change(self.payload, self.form, self.checker)
        self.checker.reset_mock()
        removed, report = apply_change(updated, {'action': 'remove', 'device_id': 'osmo_pocket_4p'}, self.checker)
        self.assertNotIn('osmo_pocket_4p', removed['firmware_index'])
        self.assertNotIn('osmo_pocket_4p', removed['sources']['device_sources'])
        self.assertNotIn('osmo_pocket_4p', removed['categories']['cameras']['devices'])
        self.checker.assert_not_called()

    def test_update_requires_known_explicit_id(self):
        with self.assertRaises(ValueError):
            apply_change(self.payload, {'action': 'update', 'name': 'Missing'}, self.checker)

    def test_mismatched_vendor_domain_is_rejected_before_fetch(self):
        self.form.update(source_url='https://dji.com.evil.example/downloads', source_type='dji_downloads')
        with self.assertRaisesRegex(ValueError, 'official'):
            apply_change(self.payload, self.form, self.checker)
        self.checker.assert_not_called()

    def test_required_vendor_fields_explain_missing_input(self):
        with self.assertRaisesRegex(ValueError, 'hardware_version'):
            build_source({'source_url': 'https://www.tp-link.com/nordic/support/download/deco-be65/', 'model': 'Deco BE65'}, 'Deco BE65')

    def test_management_accepts_new_sources_and_rejects_unrelated_github_repositories(self):
        cases = [
            ('https://www.playstation.com/en-gb/support/hardware/ps5/system-software-info/', 'playstation_support'),
            ('https://github.com/pi-hole/FTL/releases', 'pihole_releases'),
            ('https://byd.no/eie-byd/din-byd-sealion-7', 'byd_release_notes'),
            ('https://sourceforge.net/projects/asuswrt-merlin/rss?path=/RT-AX86U/Release', 'merlin_releases'),
        ]
        for url, expected in cases:
            with self.subTest(url=url):
                self.assertEqual(build_source({'source_url': url}, 'Device')['type'], expected)
        unrelated = 'https://github.com/other/FTL/releases'
        with self.assertRaisesRegex(ValueError, 'not supported automatically'):
            infer_type(unrelated)
        with self.assertRaisesRegex(ValueError, 'official GitHub releases page'):
            build_source({'source_url': unrelated, 'source_type': 'pihole_releases'}, 'Device')

    def test_explicit_variants_for_supported_vendors(self):
        cases = [
            ('https://www.sony.com/support/', 'ILCE-1M2', '', 'mdl', 'ILCE-1M2'),
            ('https://www.godox.com/firmware/', 'V860IIS Firmware', '', 'title_contains', 'V860IIS Firmware'),
            ('https://www.atomos.com/product-support/', 'Ninja V', '', 'model', 'Ninja V'),
            ('https://wiki.bambulab.com/history/', '', 'p1', 'series', 'P1'),
            ('https://www.tp-link.com/support/', 'Deco BE65', 'v2', 'hardware_version', 'V2'),
            ('https://support.apple.com/100100', '', 'ios', 'kind', 'ios'),
        ]
        for url, model, variant, field, expected in cases:
            with self.subTest(url=url):
                self.assertEqual(build_source({'source_url': url, 'model': model, 'variant': variant}, 'Device')[field], expected)

    def test_edit_keeps_all_same_vendor_model_checks_in_sync(self):
        for primary, field in [
            ({"type": "sony_cscs", "url": "https://alphauniverse.com/firmware/", "mdl": "Old"}, "mdl"),
            ({"type": "apple_support", "url": "https://support.apple.com/106340",
              "kind": "airpods", "model": "Old"}, "model"),
        ]:
            with self.subTest(field=field):
                other = {"type": "static", "release": {"version": "1"}}
                existing = dict(primary, fallback_sources=[primary.copy(), other, primary.copy()])
                before = copy.deepcopy(existing)
                updated = build_source({"model": "New"}, "Camera", existing)
                first, unchanged, last = updated["fallback_sources"]
                self.assertEqual([s[field] for s in (updated, first, last)], ["New"] * 3)
                self.assertEqual(unchanged, other)
                self.assertEqual(existing, before)

    def test_epson_category_change_drops_old_backups_but_rename_keeps_them(self):
        for backups in ({"fallback_source": {"type": "epson_japan_firmware"}},
                        {"fallback_sources": [{"type": "epson_japan_firmware"}]}):
            source = {"type": "epson_downloads", "kind": "Firmware Updater",
                      "url": "https://www.epson.eu/test?selected-os=macOS", **backups}
            key = next(iter(backups))
            self.assertIn(key, build_source({}, "Renamed", source))
            self.assertNotIn(key, build_source({"variant": "Driver"}, "Driver", source))

    def test_static_entry_needs_explicit_status(self):
        form = {'source_url': 'https://example.com/support', 'source_type': 'static', 'manual_version': 'App-managed'}
        self.assertEqual(build_source(form, 'Lamp')['release']['version'], 'App-managed')

    def test_downgrade_blocks_update(self):
        updated, _ = apply_change(self.payload, self.form, self.checker)
        self.checker.return_value['releases'][0]['version'] = '00.01.00.00'
        with self.assertRaisesRegex(ValueError, 'older latest version'):
            apply_change(updated, {'action': 'update', 'device_id': 'osmo_pocket_4p'}, self.checker)

    def test_renaming_legacy_dji_keeps_original_model_match(self):
        updated, _ = apply_change(self.payload, self.form, self.checker)
        del updated['sources']['device_sources']['osmo_pocket_4p']['model']
        revised, _ = apply_change(updated, {'action': 'update', 'device_id': 'osmo_pocket_4p', 'name': 'Travel Camera'}, self.checker)
        self.assertEqual(revised['sources']['device_sources']['osmo_pocket_4p']['model'], 'Osmo Pocket 4P')

    def test_edit_with_manual_fallback_preserves_live_check_and_untouched_health(self):
        payload = copy.deepcopy(self.payload)
        source = {
            'type': 'atomos_support', 'url': 'https://www.atomos.com/product-support/', 'model': 'Ninja V',
            'fallback_source': {'type': 'static', 'manual_verified_utc': '2026-09-28T10:16:00Z',
                                'release': self.checker.return_value['releases'][0]},
        }
        payload['categories']['cameras']['devices']['atomos_ninja_v'] = 'Atomos Ninja V'
        payload['sources']['device_sources']['atomos_ninja_v'] = source
        payload['categories']['cameras']['devices']['other'] = 'Other camera'
        payload['sources']['device_sources']['other'] = {'type': 'dji_downloads', 'url': 'https://www.dji.com/test'}
        payload['sources']['sync_status'] = {
            'last_run_utc': '2026-09-27T10:00:00Z',
            'device_health': {
                'atomos_ninja_v': {'vendor': 'atomos', 'status': 'error', 'last_success_utc': '2026-09-07T07:16:04Z'},
                'other': {'vendor': 'dji', 'status': 'error', 'consecutive_failures': 3,
                          'last_success_utc': '', 'last_error_type': 'error', 'last_error_reason': 'timeout'},
            },
        }
        prior = copy.deepcopy(payload['sources']['sync_status'])
        error = urllib.error.HTTPError(source['url'], 403, 'Forbidden', {}, None)
        self.addCleanup(error.close)
        with patch.object(atomos, 'fetch_bytes', side_effect=error):
            updated, _ = apply_change(payload, {'action': 'update', 'device_id': 'atomos_ninja_v', 'name': 'My Ninja V'})
        status = updated['sources']['sync_status']
        health = status['device_health']['atomos_ninja_v']
        self.assertEqual(health['status'], 'manual_fallback')
        self.assertEqual(health['last_success_utc'], prior['device_health']['atomos_ninja_v']['last_success_utc'])
        self.assertEqual(health['manual_verified_utc'], source['fallback_source']['manual_verified_utc'])
        self.assertIn('HTTP 403', health['last_error_reason'])
        self.assertEqual(status['last_run_utc'], prior['last_run_utc'])
        for device_id, previous in prior['device_health'].items():
            if device_id != 'atomos_ninja_v':
                self.assertEqual(status['device_health'][device_id], previous)
        self.assertEqual(payload['sources']['sync_status'], prior)


class RegistryTests(unittest.TestCase):
    def test_registry_rejects_incomplete_or_unsafe_source_configurations(self):
        from sources.registry import validate_source

        for source, message in (
            ({"type": "unknown"}, "Unknown source"),
            ({"type": "dji_downloads", "url": "https://user@www.dji.com/page"}, "credentials"),
            ({"type": "atomos_support", "url": "https://atomos.com/support"}, "needs model"),
            ({"type": "apple_support", "url": "https://support.apple.com", "kind": "beta"}, "Apple variant"),
            ({"type": "apple_support", "url": "https://support.apple.com", "kind": "airpods"}, "exact model"),
        ):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                validate_source(source)

    def test_unrelated_sourceforge_url_is_rejected_in_auto_and_explicit_modes(self):
        url = "https://sourceforge.net/projects/other/rss"
        with self.assertRaisesRegex(ValueError, "not supported automatically"):
            infer_type(url)
        with self.assertRaisesRegex(ValueError, "Asuswrt-Merlin RSS"):
            build_source({"source_url": url, "source_type": "merlin_releases"}, "Router")
