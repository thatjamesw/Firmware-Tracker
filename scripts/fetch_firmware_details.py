#!/usr/bin/env python3
"""Sync tracked firmware releases from official vendor sources into data/devices.json."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from jsonschema import ValidationError

from domain.models import list_tracked_devices
from infrastructure.http import ScanClient
from infrastructure.repository import DeviceSnapshot
from infrastructure.validation import DATA_FILE, validate_data
from reporting.summary import console_report, format_scan_summary
from scanning.pipeline import ScanOptions, run_scan


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync tracked device firmware from official vendor pages")
    parser.add_argument("--dry-run", action="store_true", help="Show changes without writing file")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose source diagnostics")
    parser.add_argument(
        "--debug-device",
        action="append",
        default=[],
        help="Device ID to emit detailed diagnostics for (can be repeated)",
    )
    parser.add_argument("--metrics-file", type=Path, help="Write scan timing and request metrics as JSON")
    parser.add_argument("--device-budget", type=float, default=ScanOptions.device_budget, help="Network budget per device across retries and fallbacks, in seconds")
    parser.add_argument("--timeout", type=int, default=ScanOptions.timeout, help="HTTP timeout seconds")
    parser.add_argument("--max-workers", type=int, default=ScanOptions.max_workers, help="Max parallel device workers")
    parser.add_argument("--retries", type=int, default=3, help="HTTP retries per request")
    parser.add_argument("--retry-backoff", type=float, default=1.5, help="Exponential backoff base seconds")
    parser.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Fail when a previously healthy dynamic source stops parsing",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        snapshot = DeviceSnapshot.load(DATA_FILE)
    except (ValidationError, ValueError) as exc:
        print(f"Data validation failed: {exc}", file=sys.stderr)
        return 1

    options = ScanOptions(
        timeout=args.timeout, device_budget=args.device_budget, max_workers=args.max_workers,
        verbose=args.verbose, debug_devices=frozenset(key.strip() for key in args.debug_device if key.strip()),
    )
    client = ScanClient(retries=args.retries, retry_backoff=args.retry_backoff)
    plan, metrics = run_scan(snapshot.payload, client, options)
    print(console_report(plan, metrics))
    blocked = bool(args.fail_on_regression and plan.regressions)
    if args.dry_run or blocked or plan.payload == snapshot.payload:
        validate_data(plan.payload)
    else:
        snapshot.save(plan.payload)
        print(f"Wrote updates to {DATA_FILE}")

    if args.metrics_file:
        args.metrics_file.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    if summary_path := os.environ.get("GITHUB_STEP_SUMMARY"):
        names = list_tracked_devices(snapshot.payload)
        with open(summary_path, "a", encoding="utf-8") as summary:
            summary.write(format_scan_summary(plan.status, [] if blocked else plan.updates, metrics, names))
    if blocked:
        print("Regressions detected. No firmware data written.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"Sync failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
