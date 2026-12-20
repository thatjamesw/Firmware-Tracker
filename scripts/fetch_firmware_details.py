#!/usr/bin/env python3
"""Sync tracked firmware releases from official vendor sources into data/devices.json."""

from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import os
import re
import socket
import sys
import time
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import ValidationError, validate as jsonschema_validate

from discovery import review_scan
from sources import SOURCE_VENDOR, SYNC_HANDLERS
from sources import apple as apple_source
from sources import atomos as atomos_source
from sources import bambu as bambu_source
from sources import tplink as tplink_source
from sources.common import (
    compare_versions, configure_fetch, device_fetch_seconds, fetch_budget,
    fetch_metrics, get_latest_active_release, normalize_releases, RETRYABLE_HTTP,
    validate_releases, write_json_atomic,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "devices.json"
SCHEMA_FILE = ROOT / "data" / "devices.schema.json"


def is_transient_network_error(exc: Exception) -> bool:
    """Detect temporary connectivity failures that should not be treated as persistent source issues."""
    if isinstance(exc, urllib.error.HTTPError):
        return int(exc.code) in RETRYABLE_HTTP
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, Exception):
        return is_transient_network_error(exc.reason)
    text = str(exc).lower()
    transient_markers = (
        "temporary failure in name resolution",
        "name or service not known",
        "nodename nor servname provided",
        "connection timed out",
        "timed out",
        "temporary failure",
    )
    if any(marker in text for marker in transient_markers):
        return True
    if isinstance(exc, TimeoutError | socket.gaierror):
        return True
    return False


def is_http_404_error(exc: Exception) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return int(exc.code) == 404
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        return isinstance(reason, urllib.error.HTTPError) and int(reason.code) == 404
    return False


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


def parse_iso_date(date_text: str) -> datetime | None:
    clean = date_text.strip()
    if clean.endswith("Z"):
        clean = f"{clean[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(clean)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def should_accept_release_update(
    current_releases: list[dict[str, Any]],
    new_releases: list[dict[str, Any]],
    source: dict[str, Any] | None,
) -> tuple[bool, str]:
    if not current_releases:
        return True, ""
    if not new_releases:
        return False, "guardrail: new parser output has no releases"
    if isinstance(source, dict) and bool(source.get("allow_regression")):
        return True, ""

    current_latest = get_latest_active_release(current_releases)
    new_latest = get_latest_active_release(new_releases)
    if not current_latest or not new_latest:
        return True, ""

    current_version = str(current_latest.get("version") or "").strip()
    new_version = str(new_latest.get("version") or "").strip()
    current_date = parse_iso_date(str(current_latest.get("released_time") or ""))
    new_date = parse_iso_date(str(new_latest.get("released_time") or ""))
    version_cmp = compare_versions(new_version, current_version)
    is_airpods_article_source = (
        isinstance(source, dict)
        and str(source.get("type") or "") == "apple_support"
        and str(source.get("kind") or "") == "airpods"
    )

    if current_version and new_version and version_cmp is not None and version_cmp > 0:
        return True, ""
    if current_version and new_version and version_cmp is not None and version_cmp < 0:
        detail = " and older latest release date" if current_date and new_date and new_date <= current_date else ""
        return (
            False,
            f"guardrail: parser returned an older latest version{detail} than current stored data",
        )

    if (
        isinstance(source, dict)
        and str(source.get("type") or "") == "apple_support"
        and current_version
        and new_version
        and current_version == new_version
        and current_date
        and not new_date
    ):
        if is_airpods_article_source or source.get("kind") == "homepod":
            # The HomePod fallback publishes versions without release dates.
            return True, ""
        return False, "guardrail: apple latest version unchanged but release date is now missing"
    if (
        isinstance(source, dict)
        and str(source.get("type") or "") == "apple_support"
        and current_version
        and new_version
        and current_version == new_version
        and current_date
        and new_date
        and new_date > current_date
    ):
        if is_airpods_article_source:
            return True, ""
        return False, "guardrail: apple latest version unchanged but release date moved later"
    if current_date and new_date and new_date < current_date:
        return (
            False,
            "guardrail: parser returned an older latest release date than current stored data",
        )
    return True, ""


def release_identity(release: dict[str, Any]) -> str:
    return str(release.get("version") or "").strip().lower()


def merge_release_metadata(
    current_releases: list[dict[str, Any]],
    new_releases: list[dict[str, Any]],
    source: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Keep incoming release identity while preserving older metadata the parser can no longer see."""
    is_airpods_article_source = (
        isinstance(source, dict)
        and str(source.get("type") or "") == "apple_support"
        and str(source.get("kind") or "") == "airpods"
    )
    current_releases = normalize_releases(current_releases)
    new_releases = normalize_releases(new_releases)
    incoming_latest = get_latest_active_release(new_releases)
    current_by_version = {
        release_identity(rel): rel
        for rel in current_releases
        if isinstance(rel, dict) and release_identity(rel)
    }
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()

    for rel in new_releases:
        key = release_identity(rel)
        if not key:
            continue
        prior = current_by_version.get(key, {})
        item = dict(rel)
        if prior:
            if (
                is_airpods_article_source
                and item.get("released_time")
                and prior.get("released_time")
            ):
                item["released_time"] = prior["released_time"]
            elif not item.get("released_time") and prior.get("released_time") and item.get("date_precision") != "unknown":
                item["released_time"] = prior["released_time"]
            note = item.get("release_note")
            prior_note = prior.get("release_note")
            if (
                isinstance(prior_note, dict)
                and isinstance(note, dict)
                and not str(note.get("en") or "").strip()
                and str(prior_note.get("en") or "").strip()
            ):
                item["release_note"] = prior_note
        merged.append(item)
        seen.add(key)

    for rel in current_releases:
        key = release_identity(rel)
        if key and key not in seen:
            preserved = dict(rel)
            preserved["active"] = bool(preserved.get("active", True))
            if (
                source and source.get("allow_regression") and incoming_latest
                and compare_versions(preserved["version"], incoming_latest["version"]) == 1
            ):
                preserved["active"] = False
            merged.append(preserved)
            seen.add(key)

    return normalize_releases(merged)


def process_device(
    device_id: str,
    device_name: str,
    source: dict[str, Any] | None,
    timeout: int,
    verbose: bool = False,
    debug_devices: set[str] | None = None,
    budget: float = 120,
    current: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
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


def prepare_release_update(
    current: list[dict[str, Any]], incoming: list[dict[str, Any]],
    source: dict[str, Any] | None, status: str = "ok",
) -> tuple[bool, str, list[dict[str, Any]]]:
    """Validate raw parser output before history can conceal a regression."""
    if status == "ok_empty":
        return True, "", current
    original = current
    current = normalize_releases(current)
    incoming = normalize_releases(incoming)
    accepted, reason = should_accept_release_update(current, incoming, source)
    return accepted, reason, merge_release_metadata(current, incoming, source) if accepted else original


def _process_device(
    device_id: str,
    device_name: str,
    source: dict[str, Any] | None,
    timeout: int,
    verbose: bool = False,
    debug_devices: set[str] | None = None,
    current: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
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

    last_result: dict[str, Any] = {}
    allowed_empty_result: dict[str, Any] | None = None
    undated_sony: dict[str, Any] | None = None
    previous_attempts = []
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
        result = {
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
                    fallback_reason=str(last_result.get("reason") or "") if used_fallback else "",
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

    final_result = undated_sony or allowed_empty_result or last_result
    if debug_enabled:
        print(f"{debug_prefix} final status={final_result.get('status')} reason={final_result.get('reason')}")
    return final_result


def build_device_health(result: dict[str, Any], prior: dict[str, Any], run_now: str) -> dict[str, Any]:
    status = str(result.get("status") or "")
    vendor = str(result.get("vendor") or "unknown")
    healthy = status in {"ok", "ok_empty"}
    health = {
        "vendor": vendor,
        "status": status,
        "last_success_utc": run_now if healthy else str(prior.get("last_success_utc") or ""),
        "consecutive_failures": 0 if healthy else int(prior.get("consecutive_failures", 0) or 0) + 1,
        "last_error_type": "" if healthy else status,
        "last_error_reason": "" if healthy else str(result.get("reason") or ""),
    }
    used_source = result.get("used_source")
    if healthy and result.get("used_fallback") and vendor == "static" and isinstance(used_source, dict):
        health.update(
            status="manual_fallback",
            last_success_utc=str(prior.get("last_success_utc") or ""),
            manual_verified_utc=str(used_source.get("manual_verified_utc") or ""),
            last_error_reason=str(result.get("fallback_reason") or ""),
        )
    return health


def build_sync_status(results: list[dict[str, Any]], prior_sync_status: dict[str, Any] | None = None) -> dict[str, Any]:
    issues = []
    transient_issues = []
    prior_streaks = prior_sync_status.get("issue_streaks", {}) if isinstance(prior_sync_status, dict) else {}
    prior_device_health = prior_sync_status.get("device_health", {}) if isinstance(prior_sync_status, dict) else {}
    prior_vendor_health = prior_sync_status.get("vendor_health", {}) if isinstance(prior_sync_status, dict) else {}
    issue_streaks: dict[str, int] = {}
    device_health: dict[str, dict[str, Any]] = {}
    health_counts = {
        "ok": 0,
        "ok_empty": 0,
        "no_entries": 0,
        "error": 0,
        "transient_error": 0,
        "guardrail_rejected": 0,
        "missing_source": 0,
    }
    by_vendor: dict[str, dict[str, Any]] = {}
    run_now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for result in results:
        status = str(result.get("status") or "")
        vendor = str(result.get("vendor") or "unknown")
        device_id = str(result.get("device_id") or "")
        reason = str(result.get("reason") or "")

        if status in health_counts:
            health_counts[status] += 1

        vendor_entry = by_vendor.setdefault(vendor, {"ok": 0, "issues": [], "transient_count": 0})
        prev_device = prior_device_health.get(device_id, {}) if isinstance(prior_device_health, dict) else {}
        device_health[device_id] = build_device_health(result, prev_device, run_now)
        if status in {"ok", "ok_empty"}:
            vendor_entry["ok"] += 1
        elif status == "transient_error":
            vendor_entry["transient_count"] += 1
            transient_issues.append({"vendor": vendor, "device_id": device_id, "status": status, "reason": reason})
        elif vendor != "static":
            vendor_entry["issues"].append({"device_id": device_id, "status": status, "reason": reason})
            streak_key = f"{vendor}:{device_id}"
            prev_streak = prior_streaks.get(streak_key, 0)
            try:
                prev_streak_num = int(prev_streak)
            except (TypeError, ValueError):
                prev_streak_num = 0
            streak_days = max(1, prev_streak_num + 1)
            issue_streaks[streak_key] = streak_days
            issues.append(
                {
                    "vendor": vendor,
                    "device_id": device_id,
                    "status": status,
                    "reason": reason,
                    "streak_days": streak_days,
                }
            )

    vendor_health = {}
    for vendor, entry in by_vendor.items():
        if vendor == "static":
            continue
        prev_vendor = prior_vendor_health.get(vendor, {}) if isinstance(prior_vendor_health, dict) else {}
        issue_count = len(entry["issues"])
        transient_count = int(entry.get("transient_count", 0))
        had_failure = issue_count > 0 or transient_count > 0
        prev_vendor_failures = int(prev_vendor.get("consecutive_failures", 0) or 0)
        vendor_health[vendor] = {
            "status": "issue" if issue_count else ("transient_issue" if transient_count else "ok"),
            "ok_count": entry["ok"],
            "issues": entry["issues"],
            "transient_count": transient_count,
            "last_success_utc": str(prev_vendor.get("last_success_utc") or "") if had_failure else run_now,
            "consecutive_failures": (prev_vendor_failures + 1) if had_failure else 0,
            "last_error_type": (
                entry["issues"][0]["status"] if issue_count else ("transient_error" if transient_count else "")
            ),
        }

    max_issue_streak_days = max(issue_streaks.values(), default=0)

    return {
        "last_run_utc": run_now,
        "health_counts": health_counts,
        "vendor_health": vendor_health,
        "device_health": device_health,
        "issues": issues,
        "transient_issues": transient_issues,
        "issue_streaks": issue_streaks,
        "max_issue_streak_days": max_issue_streak_days,
    }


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

    processed_results: list[dict[str, Any]] = []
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
            for key in ["ok", "ok_empty", "no_entries", "error", "transient_error", "guardrail_rejected", "missing_source"]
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
