import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from domain.decisions import plan_updates
from infrastructure.http import ScanClient, current_client
from infrastructure.repository import DeviceSnapshot
from infrastructure.validation import validate_data
from reporting.summary import console_report
from scanning import pipeline
from sources.registry import infer_type
from tests.release_fixture import release


NOW = "2026-12-30T06:00:00Z"


def fixture():
    devices = {"lens": "Lens", "cam": "Camera", "mic": "Microphone"}
    return {
        "categories": {"gear": {"title": "Gear", "devices": devices}},
        "sources": {"device_sources": {
            key: {"type": "dji_downloads", "url": f"https://www.dji.com/{key}"} for key in devices
        }},
        "firmware_index": {key: {"releases": [release("2.0", "2026-01-01", "")]} for key in devices},
    }


def observation(key, version="2.0", note=""):
    return dict(device_id=key, vendor="dji", source_type="dji_downloads", status="ok",
                reason="", releases=[release(version, "2026-01-01", note)])


class PipelineTests(unittest.TestCase):
    def test_batch_decision_is_replayable_and_keeps_inputs_intact(self):
        before = fixture()
        results = [observation("cam", "3.0"), observation("lens", "1.0"), observation("mic", note="edited")]
        originals = copy.deepcopy((before, results))
        plan = plan_updates(before, results, now=NOW)
        self.assertEqual(plan.updates, ["cam"])
        self.assertEqual(plan.metadata, ["mic"])
        self.assertEqual(plan.regressions, ["lens"])
        self.assertEqual(plan.status["device_health"]["lens"]["status"], "guardrail_rejected")
        self.assertEqual(plan.payload["firmware_index"]["lens"], before["firmware_index"]["lens"])
        self.assertEqual(plan, plan_updates(before, results, now=NOW))
        self.assertEqual((before, results), originals)
        validate_data(plan.payload)
        output = console_report(plan, {"discovery": {}, "elapsed_seconds": 1, "fetch": {}})
        self.assertIn("History or metadata only: mic", output)
        self.assertIn("Updated devices: cam", output)

    def test_partial_duplicate_and_unexpected_results_cannot_replace_health(self):
        for keys in (["cam"], ["cam", "cam", "mic"], ["cam", "mic", "other"]):
            with self.subTest(keys=keys), self.assertRaisesRegex(ValueError, "exactly one"):
                plan_updates(fixture(), [observation(key) for key in keys], now=NOW)

    def test_scan_shares_one_client_for_workers_and_discovery_then_restores_context(self):
        outer, client = ScanClient(), ScanClient()
        def check(key, *args, **kwargs):
            self.assertIs(current_client(), client)
            return observation(key)

        def review(*args):
            self.assertIs(current_client(), client)
            return {"cam": ["Checked"]}

        with outer.bound(), patch.object(pipeline, "process_device", side_effect=check), \
                patch.object(pipeline, "review_scan", side_effect=review):
            plan, metrics = pipeline.run_scan(fixture(), client, pipeline.ScanOptions())
            self.assertIs(current_client(), outer)
            self.assertEqual(list(plan.status["device_health"]), ["cam", "lens", "mic"])
            self.assertEqual(metrics["discovery"], {"cam": ["Checked"]})

    def test_stale_snapshot_cannot_overwrite_an_intervening_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "devices.json"
            path.write_text(json.dumps(fixture()))
            first = DeviceSnapshot.load(path)
            second = DeviceSnapshot.load(path)
            second.payload["categories"]["gear"]["title"] = "Changed"
            second.save(second.payload)
            with self.assertRaisesRegex(ValueError, "changed during"):
                first.save(first.payload)
            self.assertEqual(DeviceSnapshot.load(path).payload, second.payload)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_specific_source_domain_wins_over_parent_domain(self):
        self.assertEqual(infer_type("https://itunes.apple.com/lookup"), "final_cut_downloads")
        self.assertEqual(infer_type("https://support.apple.com/100100"), "apple_support")

    def test_dry_run_reports_changes_without_saving(self):
        import io
        import os
        import fetch_firmware_details as cli

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "devices.json"
            path.write_text(json.dumps(fixture()))
            original = path.read_bytes()
            metrics = path.with_name("metrics.json")
            summary = path.with_name("summary.md")
            with (
                patch.object(cli, "DATA_FILE", path),
                patch.object(pipeline, "process_device", side_effect=lambda key, *args, **kw: observation(key, "3.0")),
                patch.object(sys, "argv", ["scan", "--dry-run", "--metrics-file", str(metrics)]),
                patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}),
                patch("sys.stdout", new_callable=io.StringIO),
            ):
                self.assertEqual(cli.main(), 0)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(len(json.loads(metrics.read_text())["devices"]), 3)
            self.assertIn("Updated devices: 3", summary.read_text())

    def test_domain_and_reporting_are_importable_without_adapters_or_dependencies(self):
        import subprocess
        modules = [f"{group}.{path.stem}" for group in ("domain", "reporting")
                   for path in (Path(__file__).resolve().parents[1] / "scripts" / group).glob("*.py")
                   if path.stem != "__init__"]
        program = ("import sys, importlib\n"
                   "for module in sys.argv[1:]: importlib.import_module(module)\n"
                   "assert not {'sources', 'infrastructure', 'scanning'}.intersection(sys.modules)")
        subprocess.run([sys.executable, "-S", "-c", program, *modules], check=True,
                       cwd=Path(__file__).resolve().parents[1] / "scripts")
