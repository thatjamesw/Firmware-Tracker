"""Try configured sources in order, retaining evidence for each attempt."""

from typing import Any

from domain.models import Release, ScanResult
from domain.releases import (
    compare_versions, get_latest_active_release, normalize_releases,
    should_accept_release_update, validate_releases,
)
from infrastructure.http import is_transient_network_error, is_http_404_error
from sources.registry import ADAPTERS
from sources.common import ListingAbsent


def sync_device(device_name: str, source: dict[str, Any], timeout: int) -> list[Release]:
    adapter = ADAPTERS.get(source.get("type"))
    if adapter is None:
        raise ValueError("Unsupported source type")
    return adapter.fetch(device_name, source, timeout)


def try_source(device_id: str, device_name: str, source: dict, timeout: int,
               index: int = 0, debug: bool = False) -> ScanResult:
    """Classify one response without deciding which source should win."""
    kind = source.get("type", "")
    adapter = ADAPTERS.get(kind)
    result: ScanResult = {
        "device_id": device_id, "source_type": kind, "vendor": adapter.vendor if adapter else "unknown",
        "used_source": source, "used_source_index": index,
        "status": "ok", "reason": "", "releases": [],
    }
    candidate = source.copy()
    prefix = f"[debug {device_id}]"
    if debug:
        candidate.update(_debug=True, _debug_prefix=prefix)
        url = source.get("url") or source.get("page_url", "")
        print(f"{prefix} attempt={index + 1} type={kind} url={url}")
    try:
        releases = sync_device(device_name, candidate, timeout)
        validate_releases(releases, candidate)
        result["releases"] = normalize_releases(releases)
    except ListingAbsent as exc:
        result.update(status="no_entries", reason=str(exc), not_listed=True)
        return result
    except Exception as exc:
        # An adapter failure must leave the other sources available.
        if debug:
            print(f"{prefix} attempt failed: {exc}")
        if not (source.get("treat_404_as_empty") and is_http_404_error(exc)):
            result.update(status="transient_error" if is_transient_network_error(exc) else "error",
                          reason=str(exc))
            return result
        result["reason"] = "404 treated as empty result by source policy"

    if not result["releases"]:
        allowed = source.get("allow_empty")
        reason = "no firmware entries published yet" if allowed else "no firmware entries parsed"
        result.update(status="ok_empty" if allowed else "no_entries", reason=result["reason"] or reason)
    elif debug:
        latest = result["releases"][0]
        print(f"{prefix} parsed releases={len(releases)} latest={latest['version']}@{latest['released_time']}")
    return result


def check_history(result: ScanResult, current: list[Release], more: bool) -> None:
    """Reject disappearing firmware and let stale catalogues try another source."""
    if not current:
        return
    if result["status"] == "ok_empty":
        result.update(status="guardrail_rejected", reason="Previously published firmware disappeared")
    elif result["status"] == "ok" and more and ADAPTERS[result["source_type"]].check_staleness:
        accepted, reason = should_accept_release_update(current, result["releases"], result["used_source"])
        if not accepted:
            result.update(status="guardrail_rejected", reason=reason, releases=[])


def select_source(device_id: str, device_name: str, sources: list[dict], timeout: int,
                  current: list[Release], debug: bool) -> tuple[ScanResult, list[ScanResult]]:
    """Prefer a usable release, then a confirmed empty result, then the last error."""
    if not sources:
        if debug:
            print(f"[debug {device_id}] no source configured")
        return {"device_id": device_id, "source_type": "", "vendor": "unknown",
                "status": "missing_source", "reason": "no source configured", "releases": []}, []

    attempts = []
    empty = undated = None
    for index, source in enumerate(sources):
        result = try_source(device_id, device_name, source, timeout, index, debug)
        attempts.append(result)
        more = index + 1 < len(sources)
        check_history(result, current, more)
        if result["status"] == "ok_empty":
            empty = empty or result
        if result["status"] != "ok":
            continue

        adapter = ADAPTERS[result["source_type"]]
        latest = result["releases"][0]
        if undated:
            # A secondary date lookup must never replace a newer catalogue entry.
            if compare_versions(latest["version"], undated["releases"][0]["version"]) == -1:
                result = undated
        elif more and adapter.enrich_date and not latest["released_time"]:
            prior = get_latest_active_release(current)
            if not prior or prior["version"] != latest["version"] or not prior.get("released_time"):
                undated = result
                continue
        break
    else:
        result = undated or empty or attempts[-1]

    result["previous_attempts"] = [
        {"status": item["status"], "reason": item["reason"]}
        for item in attempts[:result["used_source_index"]]
    ]
    return result, attempts
