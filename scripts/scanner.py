"""Per-device attempts and fallback selection, shared by scans and edits."""

import time
from typing import Any

from health import utc_now
from models import Attempt, Release, ScanResult
from network import current_client, is_transient_network_error, is_http_404_error
from releases import (
    compare_versions, get_latest_active_release, normalize_releases,
    should_accept_release_update, validate_releases,
)
from sources import ADAPTERS
from verification import check_sources, configured_sources


def sync_device(device_name: str, source: dict[str, Any], timeout: int) -> list[Release]:
    adapter = ADAPTERS.get(source.get("type"))
    if adapter is None:
        raise ValueError("Unsupported source type")
    return adapter.fetch(device_name, source, timeout)


def process_device(
    device_id: str,
    device_name: str,
    source: dict[str, Any] | None,
    timeout: int,
    verbose: bool = False,
    debug_devices: set[str] | None = None,
    budget: float = 120,
    current: list[Release] | None = None,
    prior_health: dict | None = None,
) -> ScanResult:
    started = time.monotonic()
    client = current_client()
    with client.fetch_budget(budget):
        observed = []
        result = _process_device(device_id, device_name, source, timeout, verbose, debug_devices, current, observed)
        if prior_health is not None and source:
            def probe(alternate):
                return _process_device(device_id, device_name, alternate, timeout)
            check_sources(result, configured_sources(source), observed, current or [], prior_health, utc_now(), probe)
        elapsed = time.monotonic() - started
        fetch_elapsed = client.device_fetch_seconds()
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
    current: list[Release] | None = None,
    observed: list[ScanResult] | None = None,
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

    attempts = configured_sources(source)
    last_result: ScanResult | None = None
    allowed_empty_result: ScanResult | None = None
    undated: ScanResult | None = None
    previous_attempts: list[Attempt] = []
    for idx, candidate in enumerate(attempts):
        if last_result:
            previous_attempts.append({
                "status": last_result["status"],
                "reason": " ".join(last_result["reason"].split())[:200],
            })
        source_type = str(candidate.get("type") or "")
        adapter = ADAPTERS.get(source_type)
        vendor = adapter.vendor if adapter else "unknown"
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
        if observed is not None:
            observed.append(result)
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
            if releases and current and idx + 1 < len(attempts) and adapter and adapter.check_staleness:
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
                if undated:
                    if compare_versions(releases[0]["version"], undated["releases"][0]["version"]) == -1:
                        return undated
                elif adapter and adapter.enrich_date and not releases[0].get("released_time") and idx + 1 < len(attempts):
                    prior = get_latest_active_release(current or [])
                    if not prior or prior["version"] != releases[0]["version"] or not prior.get("released_time"):
                        undated = result
                        last_result = result
                        continue
                return result
            result.update(
                status="ok_empty" if bool(candidate.get("allow_empty")) else "no_entries",
                reason="no firmware entries published yet" if bool(candidate.get("allow_empty")) else "no firmware entries parsed",
            )
        if current and result["status"] == "ok_empty":
            result.update(status="guardrail_rejected", reason="Previously published firmware disappeared")
        # Even an allowed empty result must try the remaining fallbacks.
        if result["status"] == "ok_empty" and allowed_empty_result is None:
            allowed_empty_result = result
        last_result = result

    assert last_result is not None  # The primary source is always attempted.
    final_result = undated or allowed_empty_result or last_result
    if debug_enabled:
        print(f"{debug_prefix} final status={final_result.get('status')} reason={final_result.get('reason')}")
    return final_result
