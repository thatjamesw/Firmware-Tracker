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
from typing import Any, NotRequired, TypedDict

from jsonschema import ValidationError, validate as jsonschema_validate

from health import build_sync_status
from discovery import review_scan
from sources import SOURCE_VENDOR, SYNC_HANDLERS
from sources import apple as apple_source
from sources import atomos as atomos_source
from sources import bambu as bambu_source
from sources import tplink as tplink_source
from network import (
    configure_fetch,
    device_fetch_seconds,
    fetch_budget,
    fetch_metrics,
    is_transient_network_error,
    is_http_404_error,
)
from releases import (
    compare_versions,
    get_latest_active_release,
    normalize_releases,
    prepare_release_update,
    should_accept_release_update,
    validate_releases,
)
from sources.common import write_json_atomic

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "devices.json"
SCHEMA_FILE = ROOT / "data" / "devices.schema.json"


class Attempt(TypedDict):
    status: str
    reason: str


class ScanResult(TypedDict):
    device_id: str
    vendor: str
    source_type: str
    status: str
    reason: str
    releases: list[dict[str, Any]]
    used_source: NotRequired[dict[str, Any]]
    used_source_index: NotRequired[int]
    used_fallback: NotRequired[bool]
    previous_attempts: NotRequired[list[Attempt]]
    fallback_reason: NotRequired[str]
    timing: NotRequired[dict[str, float]]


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


def validate_payload_schema(payload: dict[str, Any]) -> None:
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    jsonschema_validate(instance=payload, schema=schema)


def list_tracked_devices(payload: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for category in payload.get("categories", {}).values():
        for device_id, device_name in category.get("devices", {}).items():
            out[device_id] = device_name
    return out


def sync_device(device_name: str, source: dict[str, Any], timeout: int) -> list[dict[str, Any]]:
    source_type = str(source.get("type") or "")
    handler = SYNC_HANDLERS.get(source_type)
    if not handler:
        return []
    return handler(device_name, source, timeout) if source_type == "dji_downloads" else handler(source, timeout)


def process_device(
    device_id: str,
    device_name: str,
    source: dict[str, Any] | None,
    timeout: int,
    verbose: bool = False,
    debug_devices: set[str] | None = None,
    budget: float = 120,
    current: list[dict[str, Any]] | None = None,
) -> ScanResult:
    started = time.monotonic()
    with fetch_budget(budget):
        result = _process_device(device_id, device_name, source, timeout, verbose, debug_devices, current)
        elapsed = time.monotonic() - started
        fetch_elapsed = device_fetch_seconds()
    result["timing"] = {
        "total_seconds": round(elapsed, 3),
        "fetch_seconds": round(fetch_elapsed, 3),
        "parse_seconds": round(max(0, elapsed - fetch_elapsed), 3),
    }
    return result


def _process_device(
    device_id: str,
    device_name: str,
    source: dict[str, Any] | None,
    timeout: int,
    verbose: bool = False,
    debug_devices: set[str] | None = None,
    current: list[dict[str, Any]] | None = None,
) -> ScanResult:
    debug_enabled = verbose or (bool(debug_devices) and device_id in (debug_devices or set()))
    debug_prefix = f"[debug {device_id}]"
    if not isinstance(source, dict):
        if debug_enabled:
            print(f"{debug_prefix} no source configured")
        return {
            "device_id": device_id,
            "status": "missing_source",
            "reason": "no source configured",
            "releases": [],
            "source_type": "",
            "vendor": "unknown",
        }

    attempts: list[dict[str, Any]] = [source]
    fallback_sources = source.get("fallback_sources")
    if isinstance(fallback_sources, list):
        for item in fallback_sources:
            if isinstance(item, dict):
                attempts.append(item)
    else:
        fallback_source = source.get("fallback_source")
        if isinstance(fallback_source, dict):
            attempts.append(fallback_source)

    last_result: ScanResult | None = None
    allowed_empty_result: ScanResult | None = None
    undated_sony: ScanResult | None = None
    previous_attempts: list[Attempt] = []
    for idx, candidate in enumerate(attempts):
        if last_result:
            previous_attempts.append({
                "status": last_result["status"],
                "reason": " ".join(last_result["reason"].split())[:200],
            })
        source_type = str(candidate.get("type") or "")
        vendor = SOURCE_VENDOR.get(source_type, "unknown")
        used_fallback = idx > 0
        candidate_url = str(candidate.get("url") or candidate.get("page_url") or "")
        candidate_for_run = dict(candidate)
        if debug_enabled:
            candidate_for_run["_debug"] = True
            candidate_for_run["_debug_prefix"] = debug_prefix
            print(
                f"{debug_prefix} attempt={idx + 1}/{len(attempts)} "
                f"type={source_type} fallback={used_fallback} url={candidate_url}"
            )
        result: ScanResult = {
            "status": "error",
            "reason": "",
            "device_id": device_id,
            "releases": [],
            "source_type": source_type,
            "vendor": vendor,
            "used_fallback": used_fallback,
            "used_source": candidate,
            "used_source_index": idx,
            "previous_attempts": previous_attempts.copy(),
        }
        try:
            releases = sync_device(device_name, candidate_for_run, timeout)
            validate_releases(releases, candidate_for_run)
            releases = normalize_releases(releases)
        except Exception as exc:  # noqa: BLE001
            if debug_enabled:
                print(f"{debug_prefix} attempt failed: {exc}")
            if is_http_404_error(exc) and bool(candidate.get("treat_404_as_empty")):
                result.update(
                    status="ok_empty" if bool(candidate.get("allow_empty")) else "no_entries",
                    reason="404 treated as empty result by source policy",
                )
            else:
                result.update(
                    status="transient_error" if is_transient_network_error(exc) else "error",
                    reason=str(exc),
                )
        else:
            if releases and current and idx + 1 < len(attempts) and vendor in {"apple", "sony", "epson"}:
                # A well-formed but stale catalogue should still try the support page.
                accepted, reason = should_accept_release_update(current, releases, candidate)
                if not accepted:
                    result.update(status="guardrail_rejected", reason=reason)
                    last_result = result
                    continue
            if releases:
                if debug_enabled:
                    latest = releases[0]
                    print(
                        f"{debug_prefix} parsed releases={len(releases)} "
                        f"latest={latest.get('version')}@{latest.get('released_time')}"
                    )
                result.update(
                    status="ok",
                    reason="fallback source used" if used_fallback else "",
                    releases=releases,
                    fallback_reason=last_result["reason"] if last_result else "",
                )
                # For a new Sony version, try CSCS for the actual release date
                # and download notes. Never replace a newer catalogue version.
                if undated_sony:
                    if compare_versions(releases[0]["version"], undated_sony["releases"][0]["version"]) == -1:
                        return undated_sony
                elif releases[0].get("evidence", {}).get("type") == "sony_alpha_universe" and idx + 1 < len(attempts):
                    prior = get_latest_active_release(current or [])
                    if not prior or prior["version"] != releases[0]["version"] or not prior.get("released_time"):
                        undated_sony = result
                        last_result = result
                        continue
                return result
            result.update(
                status="ok_empty" if bool(candidate.get("allow_empty")) else "no_entries",
                reason="no firmware entries published yet" if bool(candidate.get("allow_empty")) else "no firmware entries parsed",
            )
        # Even an allowed empty result must try the remaining fallbacks.
        if result["status"] == "ok_empty" and allowed_empty_result is None:
            allowed_empty_result = result
        last_result = result

    assert last_result is not None  # The primary source is always attempted.
    final_result = undated_sony or allowed_empty_result or last_result
    if debug_enabled:
        print(f"{debug_prefix} final status={final_result.get('status')} reason={final_result.get('reason')}")
    return final_result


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
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    try:
        validate_payload_schema(payload)
    except ValidationError as exc:
        print(f"Schema validation failed: {exc.message}", file=sys.stderr)
        return 1

    configure_fetch(retries=args.retries, retry_backoff=args.retry_backoff)
    debug_devices = set(str(device_id).strip() for device_id in (args.debug_device or []) if str(device_id).strip())

    tracked = list_tracked_devices(payload)
    device_sources = payload.get("sources", {}).get("device_sources", {})
    firmware_index = payload.setdefault("firmware_index", {})
    sources_block = payload.setdefault("sources", {})

    updated_devices: list[str] = []
    skipped_devices: list[str] = []
    regressions: list[str] = []

    futures: list[concurrent.futures.Future] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.max_workers)) as pool:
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
                )
            )

        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    processed_results: list[ScanResult] = []
    for result in sorted(results, key=lambda item: str(item.get("device_id", ""))):
        device_id = str(result["device_id"])
        status = str(result["status"])
        source_type = str(result.get("source_type") or "")
        reason = str(result.get("reason") or "")
        releases = result.get("releases") or []
        source = device_sources.get(device_id)
        effective_source = result.get("used_source")
        if not isinstance(effective_source, dict):
            effective_source = source if isinstance(source, dict) else None

        current = normalize_releases(
            firmware_index.get(device_id, {}).get("releases", [])
            if isinstance(firmware_index.get(device_id, {}), dict)
            else []
        )

        if status in {"ok", "ok_empty"}:
            accepted, guard_reason, releases = prepare_release_update(current, releases, effective_source, status)
            if not accepted:
                result["status"] = status = "guardrail_rejected"
                result["reason"] = reason = guard_reason
            elif releases != firmware_index.get(device_id, {}).get("releases", []):
                firmware_index[device_id] = {"releases": releases}
                updated_devices.append(device_id)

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
    should_write = bool(updated_devices) or prior_sync_status != sync_status

    if should_write and not args.dry_run and not strict_failure:
        write_json_atomic(DATA_FILE, payload)
        print(f"Wrote updates to {DATA_FILE}")

    metrics = {
        "elapsed_seconds": round(time.monotonic() - scan_started, 3),
        "fetch": fetch_metrics(),
        "discovery": discovery,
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


# Backward-compatible exports used by tests.
sync_bambu_wiki = bambu_source.sync_bambu_wiki
sync_atomos_support = atomos_source.sync_atomos_support
sync_apple_support = apple_source.sync_apple_support
sync_tplink_downloads = tplink_source.sync_tplink_downloads


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"Sync failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
