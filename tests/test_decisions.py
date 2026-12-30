import copy
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from infrastructure import http as network
from domain.decisions import Action, decide_release
from tests.release_fixture import release


class DecisionTests(unittest.TestCase):
    def test_decisions_are_pure_and_retain_last_good_history(self):
        current = [release("2.0", "2026-01-01", "original")]
        for version, note, extra, action in (
            ("2.0", "original", {}, Action.UNCHANGED),
            ("2.0", "edited", {}, Action.METADATA),
            ("3.0", "new", {}, Action.UPDATE),
            ("1.0", "older", {}, Action.REJECT),
            ("3.0", "conflict", {"verification": "conflict"}, Action.REVIEW),
            ("3.0", "failed", {"status": "error"}, Action.REJECT),
        ):
            with self.subTest(action=action):
                result = {"status": "ok", "reason": "", "releases": [release(version, "2026-01-01", note)], **extra}
                before = copy.deepcopy((current, result))
                decision = decide_release(current, result, {})
                self.assertEqual(decision.action, action)
                self.assertEqual(before, (current, result))
                if action in (Action.REVIEW, Action.REJECT, Action.UNCHANGED):
                    self.assertEqual(decision.releases, current)
                if action == Action.UPDATE:
                    self.assertIn(current[0], decision.releases)

    def test_decision_uses_selected_fallback_policy(self):
        current = [release("2.0", "2026-01-01", "")]
        result = {"status": "ok", "releases": [release("1.0", "2026-01-01", "")],
                  "used_source": {"allow_regression": True}}
        self.assertEqual(decide_release(current, result, {}).action, Action.UPDATE)


class ClientIsolationTests(unittest.TestCase):
    def test_overlapping_pools_isolate_responses_and_metrics(self):
        url = "https://example.org/feed"
        first, second = network.ScanClient(0), network.ScanClient(2)
        with first.worker_pool(2) as a, second.worker_pool(2) as b, patch.object(
            network.urllib.request, "urlopen", side_effect=[io.BytesIO(b"one"), io.BytesIO(b"two")]
        ) as request:
            self.assertEqual(a.submit(network.fetch_bytes, url, 1).result(), b"one")
            self.assertIsNone(b.submit(network.cached_response, url).result())
            self.assertEqual(b.submit(network.fetch_bytes, url, 1).result(), b"two")
            self.assertEqual(a.submit(network.fetch_bytes, url, 1).result(), b"one")
            self.assertEqual(request.call_count, 2)
        self.assertEqual(first.fetch_metrics()["cache_hits"], 1)
        self.assertEqual(second.fetch_metrics()["cache_hits"], 0)
        self.assertEqual(first.cached_response(url), b"one")
        self.assertEqual(second.cached_response(url), b"two")

    def test_failed_fetch_does_not_poison_another_scan(self):
        first, second = network.ScanClient(0), network.ScanClient(1)
        url = "https://example.org/feed"
        with patch.object(network.urllib.request, "urlopen", side_effect=[TimeoutError(), io.BytesIO(b"ok")]):
            with self.assertRaises(TimeoutError):
                first.fetch_bytes(url, 1)
            self.assertEqual(second.fetch_bytes(url, 1), b"ok")
            with self.assertRaises(TimeoutError):
                first.fetch_bytes(url, 1)
