import copy
import io
import json
import shlex
import socket
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from domain.health import build_device_health
from infrastructure import http as network
from domain import releases as release_rules
import fetch_firmware_details as ffd
from scanning import fallback as fallback_policy
from scanning import scanner
from infrastructure import repository
from domain.decisions import should_fail_on_source_regression
from generate_index import build_device_download_pages
from sources.registry import ADAPTERS
from sources import tplink, apple, atomos, bambu, byd, dji, godox, macos, merlin, pihole, playstation, sony


EPSON_JP_URL = 'https://www.epson.jp/support/portal/download/ew-m973a3t.htm'
EPSON_LIST = """<div id="ファームウェア_macOS_Golden_Gate"></div>
<div class="cmn-download-box">
<div class="cmn-download-box__title">最新ファームウェア・アップデーター</div>
<div>バージョン：OP09QA</div><a href="/dl_soft/readme/47299.htm">Details</a></div>""".encode()
EPSON_DETAILS = """<dl><dt>製品型番</dt><dd>EW-M973A3T</dd>
<dt>ソフトウェア名称</dt><dd>最新ファームウェア・アップデーター</dd>
<dt>Ver/Rev</dt><dd>OP09QA</dd><dt>公開日</dt><dd>2026年11月11日</dd></dl>
<a href="/dl_soft/file/47299/FWCJ21TL_OP09QA.dmg">Mac</a>""".encode()


MERLIN_FEED_URL = 'https://sourceforge.net/projects/asuswrt-merlin/rss?path=/RT-AX86U/Release'
MERLIN_STABLE_ITEM = (
    b'<item><title>/RT-AX86U/Release/RT-AX86U_3004_388.13_0.zip</title>'
    b'<pubDate>Sat, 07 Nov 2026 17:22:41 UT</pubDate></item>'
)


def release(version='1.2.0', date='2026-01-01'):
    return {'version': version, 'released_time': date, 'release_note': {'en': ''}, 'active': True}


class ReleaseContractTests(unittest.TestCase):
    def test_public_links_prefer_page_then_feed_for_every_vendor(self):
        for kind in ADAPTERS:
            with self.subTest(kind=kind):
                source = {'type': kind, 'url': 'https://example.org/feed', 'page_url': 'https://example.org/support'}
                self.assertEqual(build_device_download_pages({'id': source})['id'], source['page_url'])
                source['page_url'] = ''
                self.assertEqual(build_device_download_pages({'id': source})['id'], source['url'])
        sony_model = {'type': 'sony_cscs', 'mdl': 'SEL50F12GM'}
        self.assertEqual(build_device_download_pages({'lens': sony_model})['lens'],
                         'https://support.d-imaging.sony.co.jp/www/cscs/firm/?mdl=SEL50F12GM&lang=en&area=us')

    def test_mini_5_pro_exhausted_sources_report_failure(self):
        source = json.loads((Path(__file__).parent / "fixtures/parser-sources.json").read_text())['wa150']
        urls = [source['url'], *(item['url'] for item in source['fallback_sources'])]
        self.assertEqual(urls[0], 'https://www.dji.com/fi/mini-5-pro/downloads')
        self.assertIn('https://www.dji.com/fi/mobile/mini-5-pro/downloads', urls)

        def missing(url, timeout):
            with urllib.error.HTTPError(url, 404, 'Not Found', {}, None) as error:
                raise error

        for response, status in ((missing, 'error'), (lambda url, timeout: b'<html></html>', 'no_entries')):
            with self.subTest(status=status), patch.object(dji, 'fetch_bytes', side_effect=response) as fetch:
                result = scanner.process_device('wa150', 'Mini 5 Pro', source, 1)
                self.assertEqual([call.args[0] for call in fetch.call_args_list], urls)
                self.assertEqual(result['status'], status)

    def test_allowed_empty_primary_survives_failed_fallback(self):
        source = {'type': 'dji_downloads', 'allow_empty': True,
                  'fallback_sources': [{'type': 'dji_downloads', 'allow_empty': True}]}
        with patch.object(fallback_policy, 'sync_device', side_effect=[[], TimeoutError('fallback timed out')]) as sync:
            result = scanner.process_device('device', 'Device', source, 1)
        self.assertEqual(sync.call_count, 2)
        self.assertEqual(result['status'], 'ok_empty')
        self.assertEqual(result['used_source'], source)

    def test_all_registered_sources_share_the_contract(self):
        fixtures = Path(__file__).parent / 'fixtures'
        cases = [
            ('epson_japan_firmware', macos, {'url': EPSON_JP_URL}, EPSON_LIST + EPSON_DETAILS),
            ('epson_downloads', macos, {'kind': 'Driver', 'os': 'macOS Golden Gate 27'},
             b'<title>ET-8550 Support</title><select id="operating-system"><option selected value="macOS Golden Gate 27"></option></select>'
             b'<div class="support-resource"><span class="support-resource__title">Driver (v13.51)</span>'
             b'<div class="support-resource__attribute">v.13.51</div><div class="support-resource__attribute">20-Nov-2026</div>'
             b'<div class="support-resource__attribute">74 MB</div><div class="support-resource__attribute">.dmg</div></div>'),
            ('final_cut_downloads', macos, {},
             b'{"results":[{"trackId":424389933,"trackName":"Final Cut Pro","version":"13.0.1","currentVersionReleaseDate":"2026-12-14T18:00:54Z"}]}'),
            ('resolve_downloads', macos, {},
             b'{"downloads":[{"type":"Product Release","numericDate":1797321610000,"date":"Last Tuesday",'
             b'"urls":{"Mac OS X":[{"downloadTitle":"DaVinci Resolve 21.2.2","beta":255}]}}]}'),
            ('lightroom_downloads', macos, {},
             b'<title>Lightroom Classic</title><h2>December 2026 release (version 16.1)</h2>'),
            ('calibrite_downloads', macos, {},
             b'<div class="dLoad"><div class="dlInfo"><p><i class="fa-calendar-alt"></i>28/09/2026</p></div>'
             b'<div class="files"><a href="/calibrite-PROFILER-3.1.3.dmg">Mac</a></div></div>'),
            ('apple_support', apple, {'kind': 'ios'}, (fixtures / 'apple_100100.html').read_bytes()),
            ('atomos_support', atomos, {'article_id': 'NinjaVArticle'}, (fixtures / 'atomos_ninjav.html').read_bytes()),
            ('bambu_wiki', bambu, {'series': 'P1'}, (fixtures / 'bambu_wiki.html').read_bytes()),
            ('dji_downloads', dji, {}, (fixtures / 'dji_pocket4p.html').read_bytes()),
            ('godox_listing', godox, {'title_contains': 'V860IIS'}, b'<div class="item"><div class="tit">V860IIS Firmware <span>V1.2</span></div><div class="text">Release Date 2026-01-01</div></div></body>'),
            ('sony_cscs', sony, {'mdl': 'ILCE-1M2'}, b"<script>config={, ver: '2.0'}</script><p>2026-01-01</p>"),
            ('tplink_downloads', tplink, {'model': 'Deco BE65', 'hardware_version': 'V2'}, b'Deco BE65(EU)_V2_1.2.0 Build 20250101 Published Date: 2026-01-01'),
            ('playstation_support', playstation, {}, b'<h3>Version: 26.07-14.23.00</h3><ul><li>System fixes.</li></ul>'),
            ('pihole_releases', pihole, {'url': 'https://github.com/pi-hole/FTL/releases'},
             b'{"tag_name":"v6.9","published_at":"2026-11-11T18:50:30Z","draft":false,"prerelease":false}'),
            ('byd_release_notes', byd, {'url': 'https://byd.no/eie-byd/din-byd-sealion-7'},
             b'<h1>Din BYD Sealion 7</h1><p><strong>V3.3.0 - august 2026</strong></p><p>OTA-oppdatering</p><p>Multimediaversjon: 51.1.4.2606030.1</p>'),
            ('merlin_releases', merlin, {'url': MERLIN_FEED_URL, 'requires_date': True},
             b'<rss><channel>' + MERLIN_STABLE_ITEM + b'</channel></rss>'),
        ]
        self.assertEqual({kind for kind, *_ in cases} | {'static'}, set(ADAPTERS))
        for kind, module, options, html in cases:
            source = {'type': kind, 'url': 'https://example.com/downloads', **options}
            def fetch(url, timeout):
                return (fixtures / 'dji_pocket4p.pdf').read_bytes() if '.pdf' in url else html
            with self.subTest(kind=kind), patch.object(module, 'fetch_bytes', side_effect=fetch):
                result = scanner.process_device('device', 'Osmo Pocket 4P', source, 1)
                self.assertEqual(result['status'], 'ok', result['reason'])
                release_rules.validate_releases(result['releases'], source)
                self.assertTrue(result['releases'][0]['evidence']['source_url'].startswith('https://'))
        result = scanner.process_device('manual', 'Manual', {'type': 'static', 'release': release('App-managed', '')}, 1)
        self.assertEqual(result['status'], 'ok')

    def test_epson_recovery_tool_is_never_a_firmware_release(self):
        source = json.loads((Path(__file__).parent / "fixtures/parser-sources.json").read_text())['epson_et8550_firmware']
        html = (b'<title>ET-8550</title><select id="operating-system"><option selected value="macOS Golden Gate 27"></option></select>'
                b'<div class="support-resource"><span class="support-resource__title">Firmware Recovery Tool (vOP10QA)</span>'
                b'<div class="support-resource__attribute">v.OP10QA</div><div class="support-resource__attribute">20-Nov-2026</div>'
                b'<div class="support-resource__attribute">38 MB</div><div class="support-resource__attribute">.dmg</div></div>')
        with patch.object(macos, 'fetch_bytes', side_effect=[html, EPSON_LIST, EPSON_DETAILS]) as fetch:
            result = scanner.process_device('epson', 'ET-8550', source, 1)
            self.assertEqual(build_device_health(result, {}, 'now')['status'], 'ok')
            latest, = result['releases']
            self.assertEqual((latest['version'], latest['released_time']), ('OP09QA', '2026-11-11'))
            self.assertEqual(fetch.call_args.args[0], 'https://www.epson.jp/dl_soft/readme/47299.htm')
            self.assertEqual(latest['evidence']['source_url'], fetch.call_args.args[0])
        live = html.replace(b'Recovery Tool', b'Updater')
        with patch.object(macos, 'fetch_bytes', return_value=live):
            self.assertEqual(macos.sync_epson(source, 1)[0]['version'], 'OP10QA')
            self.assertEqual(macos.sync_epson(dict(source, kind='Driver'), 1), [])
            with self.assertRaisesRegex(ValueError, "operating system"):
                macos.sync_epson(dict(source, os='macOS Tahoe 26'), 1)

    def test_epson_missing_listing_is_distinct_from_layout_failure(self):
        source = json.loads((Path(__file__).parent / "fixtures/parser-sources.json").read_text())["epson_et8550_firmware"]
        page = (b'<title>ET-8550</title><select id="operating-system"><option selected value="macOS Golden Gate 27"></option></select>'
                b'<div class="support-resource"><span class="support-resource__title">Driver (v13.51)</span></div>')
        for body, expected in [(page, "not_listed"), (page.replace(b"Driver", b"Firmware Updater"), "error"),
                               (page.replace(b"support-resource", b"changed"), "error")]:
            with self.subTest(body=body), patch.object(macos, "fetch_bytes", side_effect=[body, EPSON_LIST, EPSON_DETAILS]):
                result = scanner.process_device("printer", "Printer", source, 1, prior_health={})
                self.assertEqual(result["source_health"][0]["status"], expected)
                self.assertEqual(result["releases"][0]["version"], "OP09QA")

    def test_epson_japan_requires_matching_package_and_catalogue(self):
        source = {'type': 'epson_japan_firmware', 'url': EPSON_JP_URL}
        for old, new in [(b'FWCJ21TL', b'FWCJ22TL'), (b'OP09QA', b'OP10QA'), (b'.dmg', b'.exe'),
                         (b'EW-M973A3T', b'EW-M873T')]:
            with self.subTest(old=old), patch.object(macos, 'fetch_bytes',
                                                     side_effect=[EPSON_LIST, EPSON_DETAILS.replace(old, new)]):
                self.assertEqual(macos.sync_epson_japan(source, 1), [])

    def test_epson_newer_month_can_have_lower_day(self):
        builds = ['OP28P8', 'OP16Q4', 'OP04Q6', 'OP09QA']
        for before, after in zip(builds, builds[1:]):
            self.assertEqual(release_rules.compare_versions(after, before), 1)
            self.assertFalse(release_rules.should_accept_release_update([release(after)], [release(before)], {})[0])

    def test_resolve_filters_studio_beta_and_non_mac_releases(self):
        data = {'downloads': [{'type': 'Product Release', 'numericDate': 1797321610000, 'date': 'Last Tuesday',
                               'urls': {'Mac OS X': [{'downloadTitle': 'DaVinci Resolve Studio 22.0', 'beta': 255},
                                                     {'downloadTitle': 'DaVinci Resolve 22.0', 'beta': 1},
                                                     {'downloadTitle': 'DaVinci Resolve 21.2.2', 'beta': 255}],
                                        'Windows': [{'downloadTitle': 'DaVinci Resolve 23.0', 'beta': 255}]}}]}
        with patch.object(macos, 'fetch_bytes', return_value=json.dumps(data).encode()):
            latest, = macos.sync_resolve({'type': 'resolve_downloads', 'url': 'https://example.org'}, 1)
        self.assertEqual((latest['version'], latest['released_time']), ('21.2.2', '2026-12-15'))

    def test_playstation_selects_latest_version_with_its_own_notes(self):
        source = {'type': 'playstation_support', 'url': 'https://www.playstation.com/example'}
        html = (
            b'<h3>Version: 26.07-14.22.00</h3><ul><li>Previous fixes.</li></ul>'
            b'<h3>Version: 26.07-14.23.00</h3><ul><li>System fixes.</li></ul>'
        )
        with patch.object(playstation, 'fetch_bytes', return_value=html):
            latest, = playstation.sync_playstation_support(source, 1)
        self.assertEqual(latest['version'], '26.07-14.23.00')
        self.assertEqual(latest['release_note']['en'], '• System fixes.')
        self.assertEqual(latest['released_time'], '')

    def test_ps5_check_recovers_when_uk_support_returns_403(self):
        source = json.loads((Path(__file__).parent / "fixtures/parser-sources.json").read_text())['playstation_5']
        us_url = 'https://www.playstation.com/en-us/support/hardware/ps5/system-software-info/'

        def fetch(url, timeout):
            if url == us_url:
                return b'<h3>Version: 26.08-14.42.00</h3><ul><li>Security fixes.</li></ul>'
            with urllib.error.HTTPError(url, 403, 'Forbidden', {}, None) as error:
                raise error

        with patch.object(playstation, 'fetch_bytes', side_effect=fetch):
            result = scanner.process_device('playstation_5', 'PlayStation 5', source, 1)
        self.assertEqual(result['status'], 'ok', result['reason'])
        self.assertEqual(result['used_source_index'], 1)
        latest, = result['releases']
        self.assertEqual(latest['version'], '26.08-14.42.00')
        self.assertEqual(latest['evidence']['source_url'], us_url)

    def test_pihole_uses_each_components_stable_release(self):
        for repo in ('pi-hole', 'web', 'FTL'):
            source = {'type': 'pihole_releases', 'url': f'https://github.com/pi-hole/{repo}/releases'}
            payload = {'tag_name': 'v6.9', 'published_at': '2026-11-11T18:50:30Z', 'draft': False, 'prerelease': False}
            with self.subTest(repo=repo), patch.object(pihole, 'fetch_bytes', return_value=json.dumps(payload).encode()) as fetch:
                latest, = pihole.sync_pihole_releases(source, 1)
                fetch.assert_called_once_with(f'https://api.github.com/repos/pi-hole/{repo}/releases/latest', 1)
                self.assertEqual(latest['version'], '6.9')
                self.assertEqual(latest['released_time'], '2026-11-11')
        payload['prerelease'] = True
        with patch.object(pihole, 'fetch_bytes', return_value=json.dumps(payload).encode()):
            self.assertEqual(pihole.sync_pihole_releases(source, 1), [])

    def test_pihole_scan_succeeds_when_anonymous_github_requests_are_rate_limited(self):
        payload = b'{"tag_name":"v6.9","published_at":"2026-11-11T18:50:30Z","draft":false,"prerelease":false}'

        def open_release(request, timeout):
            if request.get_header('Authorization') != 'Bearer test-token':
                raise urllib.error.HTTPError(request.full_url, 403, 'rate limit exceeded', {}, None)
            return io.BytesIO(payload)

        network.configure_fetch(0, 0.1)
        self.addCleanup(network.configure_fetch, 3, 1.5)
        with (patch.dict(network.os.environ, {'PIHOLE_GITHUB_TOKEN': 'test-token'}),
              patch.object(network.urllib.request, 'urlopen', side_effect=open_release)):
            for repo in ('pi-hole', 'FTL', 'web'):
                with self.subTest(repo=repo):
                    source = {'type': 'pihole_releases', 'url': f'https://github.com/pi-hole/{repo}/releases'}
                    result = scanner.process_device(repo, repo, source, 1)
                    self.assertEqual(result['status'], 'ok', result['reason'])
                    self.assertEqual(result['releases'][0]['version'], '6.9')

    def test_pihole_token_is_scoped_to_https_release_requests_and_stripped_on_redirect(self):
        endpoint = 'https://api.github.com/repos/pi-hole/FTL/releases/latest'
        with (patch.dict(network.os.environ, {'PIHOLE_GITHUB_TOKEN': 'test-token'}),
              patch.object(network.urllib.request, 'urlopen', side_effect=lambda *args, **kwargs: io.BytesIO(b'')) as request):
            for url in (endpoint.replace('https:', 'http:'), endpoint.replace('api.github.com', 'example.com'),
                        endpoint.replace('pi-hole/FTL', 'other/repo')):
                with self.subTest(url=url):
                    network.current_client()._download(url, 1)
                    self.assertIsNone(request.call_args.args[0].get_header('Authorization'))
            network.current_client()._download(endpoint, 1)
            redirect = network.urllib.request.HTTPRedirectHandler().redirect_request(
                request.call_args.args[0], None, 302, 'Found', {}, 'https://example.com/')
            self.assertIsNone(redirect.get_header('Authorization'))
        with (patch.dict(network.os.environ, {'PIHOLE_GITHUB_TOKEN': ''}),
              patch.object(network.urllib.request, 'urlopen', return_value=io.BytesIO(b'')) as request):
            network.current_client()._download(endpoint, 1)
            self.assertIsNone(request.call_args.args[0].get_header('Authorization'))

    def test_byd_fallback_scopes_the_build_and_uses_no_invented_day(self):
        source = {'type': 'byd_release_notes', 'url': 'https://www.bydauto.dk/example'}
        html = (
            b'<h1>Aktuelle softwareopdateringer for BYD SEALION 7</h1>'
            b'<h3>OTA V3.3.0 - august 2026</h3>'
            b'<p>Systemversion: 51.1.4.2606030.1</p>'
            b'<p>OTA V3.2.3 - juni 2026</p>'
            b'<p>Systemversion: 51.1.4.2604130.1</p>'
        )
        with patch.object(byd, 'fetch_bytes', return_value=html):
            latest, = byd.sync_byd_release_notes(source, 1)
        self.assertEqual(latest['version'], '3.3.0')
        self.assertIn('Denmark', latest['release_note']['en'])
        self.assertIn('51.1.4.2606030.1', latest['release_note']['en'])
        self.assertEqual(latest['released_time'], '')
        with patch.object(byd, 'fetch_bytes', return_value=html.replace(b'SEALION 7', b'SEALION 6')):
            self.assertEqual(byd.sync_byd_release_notes(source, 1), [])

    def test_merlin_accepts_only_the_configured_models_stable_packages(self):
        source = {'type': 'merlin_releases', 'url': MERLIN_FEED_URL, 'requires_date': True}
        feed = (
            b'<rss><channel>'
            + MERLIN_STABLE_ITEM.replace(b'/Release/', b'/Beta/').replace(b'388.13', b'388.99')
            + MERLIN_STABLE_ITEM.replace(b'RT-AX86U', b'RT-AX86U_PRO').replace(b'3004', b'3006')
            + MERLIN_STABLE_ITEM
            + b'</channel></rss>'
        )
        with patch.object(merlin, 'fetch_bytes', return_value=feed):
            latest, = merlin.sync_merlin_releases(source, 1)
        self.assertEqual(latest['version'], '3004_388.13_0')
        self.assertEqual(latest['released_time'], '2026-11-07')

    def test_invalid_output_tries_fallback_without_mutating_input(self):
        invalids = [None, {}, [None], [release() | {'active': 'false'}],
                    [release() | {'version': 1.2}], [release() | {'version': ''}],
                    [release() | {'released_time': '2026-02-30'}],
                    [release() | {'released_time': ''}],
                    [release() | {'release_note': {}}],
                    [release() | {'confidence': float('inf')}],
                    [release() | {'confidence': True}],
                    [release() | {'evidence': {}}],
                    [release() | {'evidence': {'type': 'listing', 'text': '', 'source_url': 'file:///tmp/test'}}]]
        fallback = {'type': 'static', 'release': release()}
        source = {'type': 'dji_downloads', 'requires_date': True, 'fallback_sources': [fallback]}
        for invalid in invalids:
            before = copy.deepcopy(invalid)
            with self.subTest(invalid=invalid), patch.object(fallback_policy, 'sync_device', side_effect=[invalid, [release()]]):
                result = scanner.process_device('camera', 'Camera', source, 1)
                self.assertEqual(result['status'], 'ok')
                self.assertEqual(result['used_source_index'], 1)
                self.assertIn('Parser contract:', result['previous_attempts'][-1]['reason'])
                self.assertEqual(invalid, before)

    def test_date_and_empty_policies(self):
        release_rules.validate_releases([release(date='')], {'type': 'static'})
        release_rules.validate_releases([release(date='')], {'type': 'atomos_support'})
        for allow_empty in (False, True):
            with patch.object(fallback_policy, 'sync_device', return_value=[]):
                result = scanner.process_device('device', 'Device', {'type': 'dji_downloads', 'allow_empty': allow_empty}, 1)
            self.assertEqual(result['status'], 'ok_empty' if allow_empty else 'no_entries')
        with self.assertRaisesRegex(ValueError, 'version_pattern'):
            release_rules.validate_releases([release('wrong')], {'type': 'sony_cscs'})

    def test_verified_new_versions_survive_missing_metadata_and_wrong_product_hints(self):
        cases = [
            (sony, sony.sync_sony_cscs, {'type': 'sony_cscs', 'mdl': 'ILCE-1M2'},
             b"<script>config={, ver: '4.00'}</script><a href='https://example.com/ILCE-1M2V900.zip'>Download</a>", '4.00'),
            (bambu, bambu.sync_bambu_wiki, {'type': 'bambu_wiki', 'series': 'P1'},
             b'<h2>X1 series Version 99.00.00.00</h2><h2>P1 series Version 99.00.00.00-beta</h2><h2>P1 series Version 02.00.00.00</h2><h2>P1 series Version 01.00.00.00 (20260101)</h2>', '02.00.00.00'),
            (atomos, atomos.sync_atomos_support, {'type': 'atomos_support', 'model': 'Ninja V'},
             b'<article class="support-product-article"><h2>Ninja V</h2><p>Current Firmware AtomOS 11.19.00</p><a href="AtomOS_99.00_Release_Notes.html">Release notes</a></article>', '11.19.00'),
            (tplink, tplink.sync_tplink_downloads, {'type': 'tplink_downloads', 'model': 'Deco BE65', 'hardware_version': 'V2'},
             b'Deco BE65(EU)_V1_99.0 Build 20261001 Deco BE65(EU)_V2_2.0 Build 20261001', '2.0 Build 20261001'),
        ]
        for module, handler, options, html, expected in cases:
            source = {'url': 'https://example.com/downloads', **options}
            with self.subTest(module=module.__name__), patch.object(module, 'fetch_bytes', return_value=html):
                releases = handler(source, 1)
                release_rules.validate_releases(releases, source)
                self.assertEqual(releases[0]['version'], expected)
                self.assertEqual(releases[0]['released_time'], '')

    def test_normalization_does_not_modify_notes(self):
        raw = release() | {'release_note': {'fr': 'Bonjour'}}
        before = copy.deepcopy(raw)
        self.assertEqual(release_rules.normalize_release(raw)['release_note'], {'en': ''})
        self.assertEqual(raw, before)

    def test_retryable_http_statuses_and_wrapped_errors(self):
        for code in (*sorted(network.RETRYABLE_HTTP), 400, 401, 403, 404):
            with self.subTest(code=code):
                error = urllib.error.HTTPError('https://example.com', code, 'temporary failure', {}, None)
                for exc in (error, urllib.error.URLError(error)):
                    self.assertEqual(network.is_transient_network_error(exc), code in network.RETRYABLE_HTTP)
                with patch.object(fallback_policy, 'sync_device', side_effect=error):
                    result = scanner.process_device('camera', 'Camera', {'type': 'sony_cscs'}, 1)
                expected = 'transient_error' if code in network.RETRYABLE_HTTP else 'error'
                self.assertEqual(result['status'], expected)
                if code in network.RETRYABLE_HTTP:
                    self.assertFalse(should_fail_on_source_regression(result['status'], result['reason']))
                error.close()
        self.assertTrue(network.is_transient_network_error(urllib.error.URLError(socket.gaierror('DNS'))))

    def test_atomic_write_preserves_data_on_partial_write_and_replace_failure(self):
        def interrupted(payload, out, **kwargs):
            out.write('{"partial":')
            raise OSError('disk full')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'devices.json'
            original = '{"last_good": true}\n'
            path.write_text(original)
            for target, failure in [('infrastructure.repository.json.dump', interrupted), ('infrastructure.repository.os.fsync', OSError('flush failed')), ('pathlib.Path.replace', OSError('replace failed'))]:
                with self.subTest(target=target), patch(target, side_effect=failure):
                    with self.assertRaises(OSError):
                        repository.write_json_atomic(path, {'new': True})
                self.assertEqual(path.read_text(), original)
                self.assertEqual(list(Path(directory).iterdir()), [path])
            repository.write_json_atomic(path, {'new': True})
            self.assertEqual(json.loads(path.read_text()), {'new': True})
            self.assertTrue(path.read_text().endswith('\n'))

    def test_allowed_correction_deactivates_higher_history(self):
        current = [release('2.0'), release('0.5')]
        before = copy.deepcopy(current)
        source = {'allow_regression': True}
        accepted, _, merged = release_rules.prepare_release_update(current, [release('1.0')], source)
        self.assertTrue(accepted)
        self.assertEqual(release_rules.get_latest_active_release(merged)['version'], '1.0')
        self.assertFalse(next(r for r in merged if r['version'] == '2.0')['active'])
        self.assertTrue(next(r for r in merged if r['version'] == '0.5')['active'])
        self.assertEqual(current, before)
        _, _, again = release_rules.prepare_release_update(merged, [release('1.0')], source)
        self.assertEqual(again, merged)

    def test_tplink_builds_survive_history_and_legacy_migration(self):
        legacy = release() | {'release_note': {'en': 'Build: 20250101'},
                              'evidence': {'type': 'tplink_download_item', 'text': '', 'source_url': 'https://www.tp-link.com/'}}
        source = {'type': 'tplink_downloads'}
        incoming = release('1.2.0 Build 20250101')
        accepted, _, merged = release_rules.prepare_release_update([legacy], [incoming], source)
        self.assertTrue(accepted)
        self.assertEqual(len(merged), 1)
        newer = release('1.2.0 Build 20250102')
        accepted, _, merged = release_rules.prepare_release_update(merged, [newer], source)
        self.assertTrue(accepted)
        self.assertEqual(len(merged), 2)
        self.assertEqual(release_rules.get_latest_active_release(merged)['version'], newer['version'])
        accepted, _, _ = release_rules.prepare_release_update(merged, [incoming], source)
        self.assertFalse(accepted)
        self.assertEqual(legacy['version'], '1.2.0')

    def test_tplink_parser_selects_newest_build_of_same_version(self):
        html = '''Deco BE65(EU)_V2_1.2.0 Build 20250101
        Published Date: 2026-01-01
        Deco BE65(EU)_V2_1.2.0 Build 20250102
        Published Date: 2026-01-01'''
        source = {'type': 'tplink_downloads', 'url': 'https://www.tp-link.com/download/', 'model': 'Deco BE65', 'hardware_version': 'V2'}
        with patch.object(tplink, 'fetch_bytes', return_value=html.encode()):
            releases = tplink.sync_tplink_downloads(source, 1)
        release_rules.validate_releases(releases, source)
        self.assertEqual(releases[0]['version'], '1.2.0 Build 20250102')

    def test_scan_persists_legacy_build_migration_without_duplicate_history(self):
        legacy = release() | {'release_note': {'en': 'Build: 20250101'},
                              'evidence': {'type': 'tplink_download_item', 'text': '', 'source_url': 'https://www.tp-link.com/'}}
        source = {'type': 'tplink_downloads', 'url': 'https://www.tp-link.com/', 'model': 'Deco BE65', 'hardware_version': 'V2'}
        payload = {'sources': {'device_sources': {'router': source}},
                   'categories': {'network': {'title': 'Network', 'devices': {'router': 'Router'}}},
                   'firmware_index': {'router': {'releases': [legacy]}}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'devices.json'
            path.write_text(json.dumps(payload))
            with (patch.object(ffd, 'DATA_FILE', path), patch.object(fallback_policy, 'sync_device', return_value=[release_rules.normalize_release(legacy)]),
                  patch.object(sys, 'argv', ['scan', '--fail-on-regression']),
                  patch.dict(ffd.os.environ, {'GITHUB_STEP_SUMMARY': ''}), patch('sys.stdout', new_callable=io.StringIO)):
                self.assertEqual(ffd.main(), 0)
            releases = json.loads(path.read_text())['firmware_index']['router']['releases']
            self.assertEqual(len(releases), 1)
            self.assertEqual(releases[0]['version'], '1.2.0 Build 20250101')

    def test_strict_scan_keeps_transient_device_and_writes_healthy_update(self):
        payload = {'sources': {'device_sources': {name: {'type': 'sony_cscs', 'mdl': name} for name in ('failed', 'healthy')}},
                   'categories': {'cameras': {'title': 'Cameras', 'devices': {'failed': 'Failed', 'healthy': 'Healthy'}}},
                   'firmware_index': {name: {'releases': [release()]} for name in ('failed', 'healthy')}}
        def sync(name, source, timeout):
            if name == 'Failed':
                error = urllib.error.HTTPError('https://example.com', 503, 'Unavailable', {}, None)
                self.addCleanup(error.close)
                raise error
            return [release('2.0')]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'devices.json'
            path.write_text(json.dumps(payload))
            with (patch.object(ffd, 'DATA_FILE', path), patch.object(fallback_policy, 'sync_device', side_effect=sync),
                  patch.object(sys, 'argv', ['scan', '--fail-on-regression']),
                  patch.dict(ffd.os.environ, {'GITHUB_STEP_SUMMARY': ''}), patch('sys.stdout', new_callable=io.StringIO)):
                self.assertEqual(ffd.main(), 0)
            updated = json.loads(path.read_text())
            self.assertEqual(updated['firmware_index']['failed'], payload['firmware_index']['failed'])
            self.assertEqual(release_rules.get_latest_active_release(updated['firmware_index']['healthy']['releases'])['version'], '2.0')

    def test_workflow_scan_keeps_empty_source_and_publishes_healthy_update(self):
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/update-and-deploy.yml').read_text()
        command = next(line.strip().removeprefix('run: ') for line in workflow.splitlines()
                       if line.strip().startswith('run: python scripts/fetch_firmware_details.py '))
        payload = {'sources': {'device_sources': {name: {'type': 'sony_cscs', 'mdl': name} for name in ('failed', 'healthy')}},
                   'categories': {'cameras': {'title': 'Cameras', 'devices': {'failed': 'Failed', 'healthy': 'Healthy'}}},
                   'firmware_index': {name: {'releases': [release()]} for name in ('failed', 'healthy')}}
        def sync(name, source, timeout):
            return [] if name == 'Failed' else [release('2.0')]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path, summary = root / 'devices.json', root / 'summary.md'
            path.write_text(json.dumps(payload))
            with (patch.object(ffd, 'DATA_FILE', path), patch.object(fallback_policy, 'sync_device', side_effect=sync),
                  patch.object(sys, 'argv', shlex.split(command)[1:]),
                  patch.dict(ffd.os.environ, {'GITHUB_STEP_SUMMARY': str(summary)}),
                  patch('sys.stdout', new_callable=io.StringIO), patch('sys.stderr', new_callable=io.StringIO)):
                # Resolve the workflow's relative metrics path inside the temporary directory.
                args = ffd.parse_args()
                args.metrics_file = root / args.metrics_file
                with patch.object(ffd, 'parse_args', return_value=args):
                    self.assertEqual(ffd.main(), 0)
            updated = json.loads(path.read_text())
            self.assertEqual(updated['firmware_index']['failed'], payload['firmware_index']['failed'])
            self.assertEqual(release_rules.get_latest_active_release(updated['firmware_index']['healthy']['releases'])['version'], '2.0')
            self.assertEqual(updated['sources']['sync_status']['device_health']['failed']['status'], 'no_entries')
            self.assertIn('Failed: no entries; no firmware entries parsed', summary.read_text())
            self.assertTrue((root / 'scan-metrics.json').is_file())
