import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from domain import releases as release_rules
from tests.release_fixture import release


class ReleaseRulesTests(unittest.TestCase):
    def test_release_guardrail_rejects_older_latest_date(self) -> None:
        current = [release('2.0.0', '2026-03-01', 'current')]
        incoming = [release('1.9.0', '2026-02-10', 'older')]

        accepted, reason = release_rules.should_accept_release_update(current, incoming, {"type": "apple_support"})
        self.assertFalse(accepted)
        self.assertIn("older latest release date", reason)

    def test_release_guardrail_rejects_apple_same_version_with_later_date(self) -> None:
        current = [release('26.3.1', '2026-03-04', 'current')]
        incoming = [release('26.3.1', '2026-03-17', 'article date changed')]

        accepted, reason = release_rules.should_accept_release_update(current, incoming, {"type": "apple_support"})
        self.assertFalse(accepted)
        self.assertIn("release date moved later", reason)

    def test_release_guardrail_allows_airpods_same_version_with_later_article_date(self) -> None:
        current = [release('8B34', '2026-01-13', 'current')]
        incoming = [release('8B34', '2026-04-25', 'article date changed')]

        accepted, reason = release_rules.should_accept_release_update(
            current,
            incoming,
            {"type": "apple_support", "kind": "airpods"},
        )
        self.assertTrue(accepted)
        self.assertEqual(reason, "")

    def test_release_guardrail_rejects_apple_same_version_when_date_disappears(self) -> None:
        current = [release('26.3.1', '2026-03-04', 'current')]
        incoming = [release('26.3.1', '', 'parser lost date')]

        accepted, reason = release_rules.should_accept_release_update(current, incoming, {"type": "apple_support"})
        self.assertFalse(accepted)
        self.assertIn("date is now missing", reason)

    def test_release_guardrail_allows_same_version_when_source_is_not_apple(self) -> None:
        current = [release('1.2.3', '2026-03-04', 'current')]
        incoming = [release('1.2.3', '2026-03-17', 'improved metadata')]

        accepted, reason = release_rules.should_accept_release_update(current, incoming, {"type": "godox_listing"})
        self.assertTrue(accepted)
        self.assertEqual(reason, "")

    def test_release_guardrail_accepts_newer_version_even_when_date_is_older(self) -> None:
        current = [release('1.9.0', '2026-03-04', 'current')]
        incoming = [release('2.0.0', '2026-02-28', 'newer firmware but stale vendor date')]

        accepted, reason = release_rules.should_accept_release_update(current, incoming, {"type": "sony_cscs"})
        self.assertTrue(accepted)
        self.assertEqual(reason, "")

    def test_release_guardrail_rejects_older_version_even_when_date_is_newer(self) -> None:
        current = [release('2.0.0', '2026-03-04', 'current')]
        incoming = [release('1.9.0', '2026-04-01', 'article date moved')]

        accepted, reason = release_rules.should_accept_release_update(current, incoming, {"type": "sony_cscs"})
        self.assertFalse(accepted)
        self.assertIn("older latest version", reason)

    def test_merge_release_metadata_preserves_history_and_missing_date(self) -> None:
        current = [
            release('1.9.0', '2026-03-04', 'current note'),
            release('1.8.0', '2026-01-01', 'older note'),
        ]
        incoming = [release('1.9.0', '', '')]

        _, _, merged = release_rules.prepare_release_update(current, incoming, None)
        self.assertEqual(merged[0]["version"], "1.9.0")
        self.assertEqual(merged[0]["released_time"], "2026-03-04")
        self.assertEqual(merged[0]["release_note"]["en"], "current note")
        self.assertEqual(merged[1]["version"], "1.8.0")

    def test_merge_release_metadata_preserves_airpods_same_version_date(self) -> None:
        current = [release('8B34', '2026-01-13', 'current note')]
        incoming = [release('8B34', '2026-04-25', 'article was republished')]

        _, _, merged = release_rules.prepare_release_update(
            current,
            incoming,
            {"type": "apple_support", "kind": "airpods"},
        )
        self.assertEqual(merged[0]["version"], "8B34")
        self.assertEqual(merged[0]["released_time"], "2026-01-13")

    def test_latest_release_prefers_newer_version_over_newer_date(self) -> None:
        releases = [
            release('1.9.0', '2026-03-04', 'older version'),
            release('2.0.0', '2026-02-28', 'newer version'),
        ]

        latest = release_rules.get_latest_active_release(releases)
        self.assertIsNotNone(latest)
        self.assertEqual(latest["version"], "2.0.0")

    def test_candidate_resolver_prefers_stronger_evidence_for_same_version(self) -> None:
        candidates = [
            release_rules.make_release_candidate(
                version="1.9.0",
                released_time="2026-04-01",
                note="filename clue",
                evidence_type="download_filename",
                evidence_text="firmware_v2.0.0.zip",
                source_url="https://example.com/downloads",
                confidence=0.55,
                rank=40,
            ),
            release_rules.make_release_candidate(
                version="1.9.0",
                released_time="2026-03-04",
                note="official table row",
                evidence_type="firmware_table_row",
                evidence_text="Firmware Version 1.9.0 Released 2026-03-04",
                source_url="https://example.com/downloads",
                confidence=0.92,
                rank=90,
            ),
        ]

        releases = release_rules.resolve_release_candidates(candidates, {})
        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "1.9.0")
        self.assertEqual(releases[0]["confidence"], 0.92)
        self.assertEqual(releases[0]["evidence"]["type"], "firmware_table_row")

    def test_candidate_resolver_accepts_newer_version_without_date(self) -> None:
        for source_type in ("dji_downloads", "sony_cscs", "godox_listing", "bambu_wiki", "tplink_downloads"):
            with self.subTest(source_type=source_type):
                candidates = [
                    release_rules.make_release_candidate(
                        version="1.0", released_time="2026-10-01", evidence_type="official_listing",
                        evidence_text="1.0", confidence=0.95,
                    ),
                    release_rules.make_release_candidate(
                        version="2.0", evidence_type="official_listing", evidence_text="2.0", confidence=0.78,
                    ),
                ]
                source = {"type": source_type}
                releases = release_rules.resolve_release_candidates(candidates, source)
                self.assertEqual(releases[0]["version"], "2.0")
                self.assertEqual(releases[0]["released_time"], "")
                accepted, reason, merged = release_rules.prepare_release_update([candidates[0]], releases, source)
                self.assertTrue(accepted, reason)
                self.assertEqual(release_rules.get_latest_active_release(merged)["version"], "2.0")
                source["requires_date"] = True
                self.assertEqual(release_rules.resolve_release_candidates(candidates, source)[0]["version"], "1.0")

    def test_candidate_resolver_applies_source_contract(self) -> None:
        candidates = [
            release_rules.make_release_candidate(
                version="release-candidate",
                evidence_type="loose_text",
                evidence_text="release-candidate",
                confidence=0.95,
                rank=99,
            ),
            release_rules.make_release_candidate(
                version="1.2.3",
                released_time="2026-04-01",
                evidence_type="table_row",
                evidence_text="Version 1.2.3",
                confidence=0.8,
                rank=80,
            ),
        ]

        releases = release_rules.resolve_release_candidates(
            candidates,
            {"expected_version_pattern": r"\d+(?:\.\d+)+"},
        )
        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "1.2.3")

    def test_candidate_resolver_applies_default_source_contracts(self) -> None:
        releases = release_rules.resolve_release_candidates(
            [
                release_rules.make_release_candidate(
                    version="release-candidate",
                    released_time="2026-04-01",
                    evidence_type="loose_text",
                    evidence_text="release-candidate",
                    confidence=0.95,
                    rank=99,
                ),
                release_rules.make_release_candidate(
                    version="11.19.00",
                    released_time="2026-04-01",
                    evidence_type="current_firmware",
                    evidence_text="AtomOS 11.19.00",
                    confidence=0.88,
                    rank=88,
                ),
            ],
            {"type": "atomos_support"},
        )

        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["version"], "11.19.00")

    def test_parse_iso_date_preserves_instant_for_offset_aware_inputs(self) -> None:
        parsed = release_rules.parse_iso_date("2026-03-06T10:00:00+02:00")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.isoformat(), "2026-03-06T08:00:00+00:00")

        parsed_z = release_rules.parse_iso_date("2026-03-06T08:00:00Z")
        self.assertIsNotNone(parsed_z)
        self.assertEqual(parsed_z.isoformat(), "2026-03-06T08:00:00+00:00")
