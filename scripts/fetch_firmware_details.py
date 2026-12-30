#!/usr/bin/env python3
"""Sync tracked firmware releases from official vendor sources into data/devices.json."""

from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import os
import re
import sys
import time
from pathlib import Path

from jsonschema import ValidationError

from decisions import Action, decide_release
from discovery import review_scan
from health import build_sync_status
from models import ScanResult
from network import configure_fetch
from scanner import process_device
from sources.common import write_json_atomic
from validate_data import DATA_FILE, list_tracked_devices, parse_data, validate_data


def is_http_forbidden_reason(reason: str) -> bool:
    # Source adapters may preserve urllib's "HTTP Error 403" wording or wrap
    # it in a clearer message such as "blocked ... (HTTP 403)". Treat both as
    # the same external access restriction so a vendor's bot protection does
    # not fail the entire multi-vendor sync.
    return bool(re.search(r"\bhttp(?:\s+error)?\s*403\b", str(reason or ""), re.I))


def should_fail_on_source_regression(status: str, reason: str) -> bool:
    if status == "error" and is_http_forbidden_reason(reason):
        return False
    return status in {"no_entries", "error", "missing_source", "guardrail_rejected"}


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
    parser.add_argument("--device-budget", type=float, default=120, help="Network budget per device across retries and fallbacks, in seconds")
    parser.add_argument("--timeout", type=int, default=30, help="HTTP timeout seconds")
    parser.add_argument("--max-workers", type=int, default=8, help="Max parallel device workers")
    parser.add_argument("--retries", type=int, default=3, help="HTTP retries per request")
    parser.add_argument("--retry-backoff", type=float, default=1.5, help="Exponential backoff base seconds")
    parser.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Fail when a previously healthy dynamic source stops parsing",
    )
    return parser.parse_args()


def format_scan_summary(sync_status: dict, updated_devices: list[str], metrics: dict, device_names: dict) -> str:
    counts = sync_status["health_counts"]
    fetch = metrics["fetch"]
    lines = [
        f"Updated devices: {len(updated_devices)}",
        f"Elapsed: {metrics['elapsed_seconds']} seconds; requests: {fetch['requests']}; retries: {fetch['retries']}",
        "Source health: " + ", ".join(f"{key}={value}" for key, value in counts.items()),
        "",
    ]
    if metrics.get("discovery"):
        lines.append("Discovery (advisory)")
        for device_id, messages in metrics["discovery"].items():
            lines.append(f"{device_names.get(device_id, device_id)}: " + "; ".join(messages))
        lines.append("")
    for device_id, health in sync_status["device_health"].items():
        label = health["status"].replace("_", " ")
        if device_id in updated_devices:
            label += "; firmware data updated"
        if health.get("manual_verified_utc"):
            label += f"; manually verified {health['manual_verified_utc']}"
        if health.get("last_error_reason"):
            label += f"; {health['last_error_reason']}"
        lines.append(f"{device_names.get(device_id, device_id)}: {label}")
    return "## Firmware scan\n\n<pre>" + html.escape("\n".join(lines)) + "</pre>\n"


def main() -> int:
    args = parse_args()
    scan_started = time.monotonic()
    try:
        payload = parse_data(DATA_FILE.read_text(encoding="utf-8"))
    except (ValidationError, ValueError) as exc:
        print(f"Data validation failed: {exc}", file=sys.stderr)
        return 1

    client = configure_fetch(retries=args.retries, retry_backoff=args.retry_backoff)
    debug_devices = set(str(device_id).strip() for device_id in (args.debug_device or []) if str(device_id).strip())

    tracked = list_tracked_devices(payload)
    device_sources = payload.get("sources", {}).get("device_sources", {})
    firmware_index = payload.setdefault("firmware_index", {})
    sources_block = payload.setdefault("sources", {})

    updated_devices: list[str] = []
    metadata_changes = []
    skipped_devices: list[str] = []
    regressions: list[str] = []

    futures: list[concurrent.futures.Future] = []
    with client.worker_pool(args.max_workers) as pool:
        for device_id, device_name in tracked.items():
            futures.append(
                pool.submit(
                    process_device,
                    device_id,
                    device_name,
                    device_sources.get(device_id),
                    args.timeout,
                    args.verbose,
                    debug_devices,
                    args.device_budget,
                    firmware_index.get(device_id, {}).get("releases", []),
                    sources_block.get("sync_status", {}).get("device_health", {}).get(device_id, {}),
                )
            )

        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    processed_results: list[ScanResult] = []
    for result in sorted(results, key=lambda item: str(item.get("device_id", ""))):
        device_id = str(result["device_id"])
        status = str(result["status"])
        source_type = str(result.get("source_type") or "")
        reason = str(result.get("reason") or "")
        current = firmware_index.get(device_id, {}).get("releases", [])
        decision = decide_release(current, result, device_sources.get(device_id))
        if decision.action in {Action.UPDATE, Action.METADATA}:
            firmware_index[device_id] = {"releases": decision.releases}
            changes = updated_devices if decision.action == Action.UPDATE else metadata_changes
            changes.append(device_id)
        elif decision.action == Action.REJECT and status in {"ok", "ok_empty"}:
            result["status"] = status = "guardrail_rejected"
            result["reason"] = reason = decision.reason

        processed_results.append(result)
        if status not in {"ok", "ok_empty"}:
            skipped_devices.append(f"{device_id} ({reason})")
        if source_type != "static" and current and should_fail_on_source_regression(status, reason):
            regressions.append(f"{device_id} ({status}: {reason})")

    prior_sync_status = sources_block.get("sync_status")
    sync_status = build_sync_status(processed_results, prior_sync_status if isinstance(prior_sync_status, dict) else None)
    review_started = time.monotonic()
    discovery = review_scan(processed_results, sync_status, prior_sync_status or {}, tracked)
    review_seconds = round(time.monotonic() - review_started, 3)
    sources_block["sync_status"] = sync_status
    for device_id, messages in discovery.items():
        print(f"Discovery [{device_id}]: " + "; ".join(messages))

    if updated_devices:
        print("Updated devices:", ", ".join(updated_devices))
    else:
        print("No firmware updates found from configured official sources.")

    if metadata_changes:
        print("History or metadata only:", ", ".join(metadata_changes))

    if skipped_devices:
        print("Skipped devices:")
        for item in skipped_devices:
            print(f"- {item}")

    counts = sync_status.get("health_counts", {})
    print(
        "Source health summary: "
        + ", ".join(
            f"{key}={counts.get(key, 0)}"
            for key in counts
        )
    )

    if sync_status.get("issues"):
        print("Source issues detected (app will continue using last known good data):")
        for issue in sync_status["issues"]:
            print(
                f"- {issue['vendor']}: {issue['device_id']} ({issue['status']}: {issue['reason']})"
            )
    if sync_status.get("transient_issues"):
        print("Transient source fetch issues detected (not surfaced as persistent UI source issues):")
        for issue in sync_status["transient_issues"]:
            print(
                f"- {issue['vendor']}: {issue['device_id']} ({issue['status']}: {issue['reason']})"
            )

    strict_failure = bool(regressions and args.fail_on_regression)
    should_write = bool(updated_devices or metadata_changes) or prior_sync_status != sync_status

    validate_data(payload)
    if should_write and not args.dry_run and not strict_failure:
        write_json_atomic(DATA_FILE, payload)
        print(f"Wrote updates to {DATA_FILE}")

    metrics = {
        "elapsed_seconds": round(time.monotonic() - scan_started, 3),
        "fetch": client.fetch_metrics(),
        "discovery": discovery,
        "metadata_changes": metadata_changes,
        "discovery_seconds": review_seconds,
        "devices": {r["device_id"]: r.get("timing", {}) for r in processed_results},
    }
    print("Scan metrics: " + json.dumps({"elapsed_seconds": metrics["elapsed_seconds"], **metrics["fetch"]}))
    if args.metrics_file:
        args.metrics_file.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")

    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(format_scan_summary(sync_status, [] if strict_failure else updated_devices, metrics, tracked))

    if strict_failure:
        print("Regressions detected. No firmware data written.", file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"Sync failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
