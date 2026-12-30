import io
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from sources import common, dji, apple, atomos, bambu, godox
from domain.releases import prepare_release_update
from domain.health import build_sync_status
from infrastructure import http as network
from domain import releases as release_rules
import fetch_firmware_details as ffd
from scanning import fallback as fallback_policy
from scanning import scanner
from scanning import pipeline
from reporting.summary import format_scan_summary

FIXTURES = Path(__file__).parent / 'fixtures'


class FetchTests(unittest.TestCase):
    def setUp(self):
        network.configure_fetch(2, 0.1)

    def tearDown(self):
        network.configure_fetch(3, 1.5)

    def test_concurrent_requests_share_one_download(self):
        entered, release = threading.Event(), threading.Event()
        def download(*args):
            entered.set()
            self.assertTrue(release.wait(2))
            return b'page'
        with patch.object(network.ScanClient, '_download', side_effect=download) as request:
            with network.current_client().worker_pool(3) as pool:
                first = pool.submit(network.fetch_bytes, 'https://example.com/shared', 3)
                self.assertTrue(entered.wait(2))
                others = [pool.submit(network.fetch_bytes, 'https://example.com/shared#section', 3) for _ in range(2)]
                release.set()
                self.assertEqual([f.result() for f in [first, *others]], [b'page'] * 3)
            self.assertEqual(request.call_count, 1)
            self.assertEqual(network.current_client().fetch_metrics()['cache_hits'], 2)

    def test_shared_download_wait_respects_timeout_and_device_budget(self):
        for timeout, budget in [(0.03, 5), (5, 0.03)]:
            with self.subTest(timeout=timeout, budget=budget):
                network.configure_fetch(2, 0.1)
                entered, release = threading.Event(), threading.Event()

                def download(*args):
                    entered.set()
                    release.wait(2)
                    return b'page'

                with patch.object(network.ScanClient, '_download', side_effect=download) as request:
                    with network.current_client().worker_pool(1) as pool:
                        owner = pool.submit(network.fetch_bytes, 'https://example.com/shared', 5)
                        try:
                            self.assertTrue(entered.wait(2))
                            with network.current_client().fetch_budget(budget), self.assertRaises(TimeoutError):
                                network.fetch_bytes('https://example.com/shared', timeout)
                            self.assertFalse(owner.done())
                        finally:
                            release.set()
                        self.assertEqual(owner.result(timeout=2), b'page')
                    # A waiter's timeout must not cancel or poison the shared result.
                    self.assertEqual(network.fetch_bytes('https://example.com/shared', 5), b'page')
                    self.assertEqual(request.call_count, 1)

    def test_permanent_http_errors_are_not_retried_and_failures_are_shared(self):
        for code in (400, 401, 403, 404, 410):
            with self.subTest(code=code):
                network.configure_fetch(2, 0.1)
                error = urllib.error.HTTPError('https://example.com', code, 'error', {}, io.BytesIO())
                with patch.object(network.urllib.request, 'urlopen', side_effect=error) as request, patch.object(network.time, 'sleep') as sleep:
                    for _ in range(2):
                        with self.assertRaises(urllib.error.HTTPError):
                            network.fetch_bytes('https://example.com', 5)
                    self.assertEqual(request.call_count, 1)
                    sleep.assert_not_called()

    def test_retry_after_is_honored_and_metrics_record_success(self):
        error = urllib.error.HTTPError('https://example.com', 429, 'slow down', {'Retry-After': '2'}, io.BytesIO())
        with patch.object(network.urllib.request, 'urlopen', side_effect=[error, io.BytesIO(b'ok')]) as request, patch.object(network.time, 'sleep') as sleep:
            self.assertEqual(network.fetch_bytes('https://example.com', 5), b'ok')
            sleep.assert_called_once_with(2.0)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(network.current_client().fetch_metrics()['bytes_downloaded'], 2)
            self.assertEqual(network.current_client().fetch_metrics()['retries'], 1)

    def test_retry_delay_does_not_exceed_device_budget(self):
        error = urllib.error.HTTPError('https://example.com', 503, 'unavailable', {'Retry-After': '60'}, io.BytesIO())
        with network.current_client().fetch_budget(0.1), patch.object(network.urllib.request, 'urlopen', side_effect=error), patch.object(network.time, 'sleep') as sleep:
            with self.assertRaises(TimeoutError):
                network.fetch_bytes('https://example.com', 5)
            sleep.assert_not_called()

    def test_oversized_response_is_rejected(self):
        with patch.object(network, 'MAX_RESPONSE_BYTES', 4), patch.object(network.urllib.request, 'urlopen', return_value=io.BytesIO(b'12345')):
            with self.assertRaisesRegex(ValueError, 'limit'):
                network.fetch_bytes('https://example.com', 5)

    def test_cache_resets_between_scans(self):
        with patch.object(network.ScanClient, '_download', return_value=b'ok') as request:
            network.fetch_bytes('https://example.com', 5)
            network.configure_fetch(0, 1)
            network.fetch_bytes('https://example.com', 5)
            self.assertEqual(request.call_count, 2)

    def test_per_host_concurrency_limit(self):
        lock = threading.Lock()
        active = peak = 0
        def open_url(*args, **kwargs):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.02)
            with lock:
                active -= 1
            return io.BytesIO(b'ok')
        with patch.object(network.urllib.request, 'urlopen', side_effect=open_url):
            with network.current_client().worker_pool(6) as pool:
                list(pool.map(lambda i: network.fetch_bytes(f'https://example.com/{i}', 5), range(6)))
        self.assertEqual(peak, 2)


class RobustParserTests(unittest.TestCase):
    def test_scan_summary_includes_updates_fallbacks_failures_and_timing_safely(self):
        status = {'health_counts': {'ok': 1, 'error': 1}, 'device_health': {
            'manual': {'status': 'manual_fallback', 'manual_verified_utc': '2026-09-28T10:16:00Z',
                       'last_error_reason': 'HTTP 403'},
            'failed': {'status': 'error', 'last_error_reason': '<script>bad source</script>'},
        }}
        metrics = {'elapsed_seconds': 12.5, 'fetch': {'requests': 3, 'retries': 1}}
        summary = format_scan_summary(status, ['manual'], metrics, {'manual': 'Recorder', 'failed': 'Camera <1>'})
        self.assertIn('Updated devices: 1', summary)
        self.assertIn('12.5 seconds; requests: 3; retries: 1', summary)
        self.assertIn('Recorder: manual fallback; firmware data updated; manually verified 2026-09-28', summary)
        self.assertIn('HTTP 403', summary)
        self.assertIn('Camera &lt;1&gt;: error; &lt;script&gt;bad source&lt;/script&gt;', summary)
        self.assertNotIn('<script>', summary)

    def test_strict_scan_failure_still_writes_summary_and_metrics(self):
        release = {'version': '2.0', 'released_time': '2026-01-01', 'active': True, 'release_note': {'en': ''}}
        payload = {
            'sources': {'device_sources': {'camera': {'type': 'dji_downloads', 'url': 'https://www.dji.com/test'}}},
            'categories': {'cameras': {'title': 'Cameras', 'devices': {'camera': 'Camera'}}},
            'firmware_index': {'camera': {'releases': [release]}},
        }
        result = {'device_id': 'camera', 'vendor': 'dji', 'source_type': 'dji_downloads',
                  'status': 'error', 'reason': 'source parsing failed', 'releases': []}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data, summary, metrics = root / 'devices.json', root / 'summary.md', root / 'metrics.json'
            original = json.dumps(payload)
            data.write_text(original)
            with (
                patch.object(ffd, 'DATA_FILE', data),
                patch.object(pipeline, 'process_device', return_value=result),
                patch.object(sys, 'argv', ['scan', '--fail-on-regression', '--metrics-file', str(metrics)]),
                patch.dict(ffd.os.environ, {'GITHUB_STEP_SUMMARY': str(summary)}),
                patch('sys.stdout', new_callable=io.StringIO),
                patch('sys.stderr', new_callable=io.StringIO),
            ):
                self.assertEqual(ffd.main(), 2)
            self.assertIn('Camera: error; source parsing failed', summary.read_text())
            self.assertIn('error=1', summary.read_text())
            self.assertEqual(json.loads(metrics.read_text())['fetch']['requests'], 0)
            self.assertEqual(data.read_text(), original)

    def test_latest_active_release_handles_empty_inactive_and_tied_versions(self):
        self.assertIsNone(release_rules.get_latest_active_release([]))
        releases = [
            {'version': '9.0', 'released_time': '2026-10-01', 'active': False},
            {'version': '1.10', 'released_time': '2026-01-01', 'active': True},
            {'version': '1.9', 'released_time': '2026-10-01', 'active': True},
            {'version': '1.10', 'released_time': '2026-02-01', 'active': True},
        ]
        original = releases.copy()
        self.assertIs(release_rules.get_latest_active_release(releases), releases[-1])
        self.assertEqual(releases, original)
        self.assertIsNone(release_rules.get_latest_active_release(releases[:1]))

    def test_failed_scans_preserve_last_success_and_increment_failures_once(self):
        for vendor in ('dji', 'static'):
            for status in ('error', 'transient_error', 'no_entries', 'missing_source', 'guardrail_rejected'):
                with self.subTest(vendor=vendor, status=status):
                    prior = {'device_health': {'camera': {'last_success_utc': '2026-01-01T00:00:00Z', 'consecutive_failures': 2}}}
                    result = {'device_id': 'camera', 'vendor': vendor, 'status': status, 'reason': 'failed check'}
                    summary = build_sync_status([result], prior)
                    health = summary['device_health']['camera']
                    self.assertEqual(health['last_success_utc'], '2026-01-01T00:00:00Z')
                    self.assertEqual(health['consecutive_failures'], 3)
                    self.assertEqual(health['last_error_type'], status)
                    self.assertEqual(health['last_error_reason'], 'failed check')
                    self.assertEqual(bool(summary['issues']), vendor != 'static' and status != 'transient_error')
                    self.assertEqual(bool(summary['transient_issues']), status == 'transient_error')
                    self.assertEqual(prior['device_health']['camera']['consecutive_failures'], 2)

    def test_failed_fallback_reports_last_attempt_and_source_policy(self):
        for allow_empty in (False, True):
            with self.subTest(allow_empty=allow_empty):
                fallback = {'type': 'dji_downloads', 'url': 'https://example.com/fallback',
                            'treat_404_as_empty': True, 'allow_empty': allow_empty}
                source = {'type': 'dji_downloads', 'url': 'https://example.com/primary', 'fallback_source': fallback}
                error = urllib.error.HTTPError(fallback['url'], 404, 'Not Found', {}, None)
                self.addCleanup(error.close)
                with patch.object(fallback_policy, 'sync_device', side_effect=[TimeoutError('primary timed out'), error]) as sync:
                    result = scanner.process_device('camera', 'Camera', source, 5)
                self.assertEqual(sync.call_count, 2)
                self.assertEqual(result['status'], 'ok_empty' if allow_empty else 'no_entries')
                self.assertEqual(result['releases'], [])
                self.assertEqual(result['reason'], '404 treated as empty result by source policy')
                self.assertTrue(result['used_fallback'])
                self.assertIs(result['used_source'], fallback)
                self.assertEqual(result['used_source_index'], 1)

    def test_bambu_firmware_heading_accepts_inline_markup(self):
        html = '<template slot="contents"><h2>P1 <em>series</em> Version <span>01.09.01.00</span> (20260114)</h2></template>'
        with patch.object(bambu, 'fetch_bytes', return_value=html.encode()):
            releases = bambu.sync_bambu_wiki({'url': 'https://wiki.bambulab.com/test', 'series': 'P1'}, 5)
        self.assertEqual([(r['version'], r['released_time']) for r in releases], [('01.09.01.00', '2026-01-14')])

    def test_apple_date_falls_back_to_paragraph_when_table_has_no_matching_row(self):
        html = '<table><tr><td>Other release</td></tr></table><p>iOS 27 — 14 Sep 2026</p>'
        self.assertEqual(apple.extract_row_release_date(html, 'ios', '27'), '2026-09-14')

    def test_godox_scans_newer_pages_before_stored_location(self):
        source = {'url': 'https://www.godox.com/firmware-flash/', 'page_count': 4,
                  'title_contains': 'AD400ProII Firmware'}
        other = '<div class="item"><div class="tit">Other Firmware V1.0</div></div>'
        target = '<div class="item"><div class="tit">AD400ProII Firmware V1.22</div><div class="text">Release Date 2026/09/28</div></div>'
        with patch.object(godox, 'fetch_bytes', side_effect=[other.encode(), target.encode()]) as fetch:
            releases = godox.sync_godox_listing(source, 5)
        self.assertEqual(releases[0]['version'], '1.22')
        self.assertEqual(releases[0]['evidence']['source_url'], 'https://www.godox.com/firmware-flash_2/')
        self.assertEqual([call.args[0] for call in fetch.call_args_list],
                         ['https://www.godox.com/firmware-flash/', 'https://www.godox.com/firmware-flash_2/'])

    def test_dji_real_pdf_extracts_camera_not_app_or_accessory_versions(self):
        releases = dji.parse_dji_release_pdf((FIXTURES / 'dji_pocket4p.pdf').read_bytes(), 'Osmo Pocket 4P')
        self.assertEqual(releases[0]['version'], '01.01.71.31')
        self.assertEqual(releases[0]['released_time'], '2026-09-03')
        self.assertGreater(len(releases), 1)
        self.assertIn('Google Drive, OneDrive', releases[0]['release_note']['en'])
        self.assertNotIn('2.11.8', [r['version'] for r in releases])

    def test_dji_modern_markup_and_pdf_fallback(self):
        html = (FIXTURES / 'dji_pocket4p.html').read_text()
        items = dji.parse_dji_release_note_items(html)
        self.assertEqual(len(items), 1)
        self.assertIn('/RN/', items[0]['href'])
        good = (FIXTURES / 'dji_pocket4p.pdf').read_bytes()
        with patch.object(dji, 'pick_dji_release_notes_pdfs', return_value=['/bad.pdf', items[0]['href']]), patch.object(dji, 'fetch_bytes', side_effect=[html.encode(), b'not a PDF', good]) as fetch:
            releases = dji.sync_dji_downloads('Osmo Pocket 4P', {'url': 'https://www.dji.com/global/downloads/products/osmo-pocket-4p'}, 5)
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(releases[0]['version'], '01.01.71.31')
        self.assertEqual(releases[0]['evidence']['source_url'], items[0]['href'])

    def test_dji_attributes_classes_and_query_strings_can_change(self):
        html = """<li data-id='x' class='extra groups-download-item'>
        <div class='other groups-item-name'><b>DJI Mini 5 Pro</b> - Release Notes</div>
        <a class='download-file' href='/RN/notes.pdf?download=1'>PDF</a></li>"""
        self.assertEqual(dji.pick_dji_release_notes_pdfs(dji.parse_dji_release_note_items(html), 'Mini 5 Pro')[0], '/RN/notes.pdf?download=1')

    def test_apple_latest_phrase_can_contain_inline_tags(self):
        html = '<p>The latest version of <b>iOS</b> is <span>26.6.1</span>.</p><table><tr><td>iOS 26.6.1</td><td>17 August 2026</td></tr></table>'
        with patch.object(apple, 'fetch_bytes', return_value=html.encode()):
            releases = apple.sync_apple_support({'type': 'apple_support', 'kind': 'ios', 'url': 'https://support.apple.com/test'}, 5)
        self.assertEqual(releases[0]['version'], '26.6.1')
        self.assertEqual(releases[0]['released_time'], '2026-08-17')

    def test_atomos_article_is_isolated_and_upload_month_is_not_a_date(self):
        html = """<section id='NinjaVArticle' class='support-product-article changed'><h3>Ninja V</h3><div><h2>Current Firmware</h2><p>AtomOS <b>11.19.00</b></p><a href='/2026/04/notes.html'>Release notes</a></div></section><section id='NinjaVPlusArticle' class='support-product-article'><h3>Ninja V+</h3><div><h2>Current Firmware</h2><p>AtomOS 99.0</p></div></section>"""
        with patch.object(atomos, 'fetch_bytes', return_value=html.encode()):
            releases = atomos.sync_atomos_support({'type': 'atomos_support', 'url': 'https://www.atomos.com/product-support/', 'model': 'Ninja V'}, 5)
        self.assertEqual(releases[0]['version'], '11.19.00')
        self.assertEqual(releases[0]['released_time'], '')

    def test_atomos_model_match_is_exact_and_does_not_match_ninja_v_plus(self):
        html = """<div class='support-product-article'><h3>Ninja V+</h3><h2>Current Firmware</h2><p>AtomOS 12.0</p></div>"""
        with patch.object(atomos, 'fetch_bytes', return_value=html.encode()):
            releases = atomos.sync_atomos_support({'type': 'atomos_support', 'url': 'https://www.atomos.com/product-support/', 'model': 'Ninja V'}, 5)
        self.assertEqual(releases, [])

    def test_atomos_access_denied_explains_the_source_failure(self):
        url = 'https://www.atomos.com/product-support/'
        error = urllib.error.HTTPError(url, 403, 'Forbidden', {}, None)
        self.addCleanup(error.close)
        with patch.object(atomos, 'fetch_bytes', side_effect=error):
            with self.assertRaisesRegex(RuntimeError, 'blocked automated firmware checks.*403'):
                atomos.sync_atomos_support({'url': url, 'model': 'Ninja V'}, 5)

    def test_atomos_403_uses_verified_manual_fallback_without_claiming_a_live_check(self):
        source = {
            'type': 'atomos_support', 'url': 'https://www.atomos.com/product-support/', 'model': 'Ninja V',
            'fallback_source': {
                'type': 'static', 'manual_verified_utc': '2026-09-28T10:16:00Z',
                'release': {'version': '11.19.00', 'released_time': '2026-09-11',
                            'release_note': {'en': 'Official Atomos release notes.'}, 'active': True},
            },
        }
        error = urllib.error.HTTPError(source['url'], 403, 'Forbidden', {}, None)
        self.addCleanup(error.close)
        with patch.object(atomos, 'fetch_bytes', side_effect=error):
            result = scanner.process_device('atomos_ninja_v', 'Atomos Ninja V', source, 5)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['releases'][0]['version'], '11.19.00')
        prior = {'device_health': {'atomos_ninja_v': {'last_success_utc': '2026-09-07T07:16:04Z'}}}
        health = build_sync_status([result], prior)['device_health']['atomos_ninja_v']
        self.assertEqual(health['status'], 'manual_fallback')
        self.assertEqual(health['last_success_utc'], '2026-09-07T07:16:04Z')
        self.assertEqual(health['manual_verified_utc'], '2026-09-28T10:16:00Z')
        self.assertIn('HTTP 403', health['last_error_reason'])

    def test_atomos_other_http_errors_are_preserved(self):
        url = 'https://www.atomos.com/product-support/'
        error = urllib.error.HTTPError(url, 503, 'Unavailable', {}, None)
        self.addCleanup(error.close)
        with patch.object(atomos, 'fetch_bytes', side_effect=error):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                atomos.sync_atomos_support({'url': url, 'model': 'Ninja V'}, 5)
        self.assertEqual(caught.exception.code, 503)

    def test_invalid_calendar_dates_rejected(self):
        for value in ('2026-02-30', '2026-13-01', '2025-02-29'):
            self.assertEqual(common.as_iso_date(value), '')
            candidate = release_rules.make_release_candidate(version='1.0', released_time=value, evidence_type='test', evidence_text='test')
            self.assertEqual(release_rules.resolve_release_candidates([candidate], {}), [])

    def test_guardrail_runs_before_metadata_merge(self):
        release = lambda v, d: {'version': v, 'released_time': d, 'active': True, 'release_note': {'en': ''}}
        current = [release('2.0', '2026-05-01')]
        accepted, reason, merged = prepare_release_update(current, [release('1.0', '2026-01-01')], {})
        self.assertFalse(accepted)
        self.assertEqual(merged, current)
        accepted, _, _ = prepare_release_update(current, [release('2.0', '')], {'type': 'apple_support', 'kind': 'ios'})
        self.assertFalse(accepted)
        accepted, _, merged = prepare_release_update(current, [], {'allow_empty': True}, 'ok_empty')
        self.assertTrue(accepted)
        self.assertEqual(merged, current)

    def test_explicit_unknown_date_does_not_restore_fabricated_history_date(self):
        prior = [{"version": "11.19.00", "released_time": "2026-04-01", "active": True, "release_note": {"en": ""}}]
        incoming = [{**prior[0], "released_time": "", "date_precision": "unknown"}]
        accepted, _, releases = prepare_release_update(prior, incoming, {"type": "atomos_support"})
        self.assertTrue(accepted)
        self.assertEqual(releases[0]["released_time"], "")

    def test_dji_filename_fallback_survives_all_class_name_changes(self):
        html = '<article><a href="/RN/DJI_Osmo_Pocket_4P_Release_Notes_en.pdf">Download</a></article>'
        items = dji.parse_dji_release_note_items(html)
        self.assertTrue(dji.pick_dji_release_notes_pdfs(items, "Osmo Pocket 4P"))
        self.assertFalse(dji.pick_dji_release_notes_pdfs(items, "Osmo Pocket 4"))
