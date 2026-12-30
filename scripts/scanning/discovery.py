"""Advisory checks over completed downloads. Never select or publish a release here."""

import hashlib
from datetime import datetime

from domain.health import HEALTHY
from domain.releases import compare_versions, get_latest_active_release, version_sort_key
from sources import apple, dji, godox, tplink

DOWNLOAD_EVIDENCE = {
    "dji_downloads": dji.download_evidence,
    "godox_listing": godox.download_evidence,
    "tplink_downloads": tplink.download_evidence,
}


def manual_review(verified: str | None, now: str) -> str:
    try:
        stamp = datetime.fromisoformat(verified)
        age = (datetime.fromisoformat(now) - stamp).days
    except (TypeError, ValueError):
        return "Review required: missing or invalid manual verification date"
    if age < 0:
        return "Review required: manual verification date is in the future"
    if age >= 90:
        label = "Attention required"
    elif age >= 60:
        label = "Review overdue"
    elif age >= 30:
        label = "Review recommended"
    else:
        label = "Recently verified"
    return f"{label}: last manual check {age} days ago"


def review_downloads(result: dict, name: str, health: dict, previous: dict | None, messages: list[str]):
    source = result["used_source"]
    latest = get_latest_active_release(result["releases"])
    paths, versions = DOWNLOAD_EVIDENCE[source["type"]](source, name, latest)
    version = latest["version"] if latest else ""
    if versions:
        candidate = max(versions, key=version_sort_key)
        if not latest:
            messages.append(f"Review: download suggests {candidate} but no release parsed")
        elif compare_versions(candidate, version) != 0:
            messages.append(f"Conflict: download {candidate}, parsed {version}")
    if not paths:
        if previous and result["status"] in {"ok", "no_entries", "ok_empty"}:
            messages.append("Review: previously observed firmware evidence missing")
        return
    digest = hashlib.sha256("\n".join(sorted(paths)).encode()).hexdigest()
    if previous and previous["digest"] != digest and (not version or previous["version"] == version):
        messages.append("Review: firmware evidence changed without a new parsed version")
    if latest and result["status"] == "ok":
        health["firmware_fingerprint"] = {"digest": digest, "version": version}


def review_scan(results: list[dict], status: dict, prior: dict, names: dict) -> dict:
    findings = {}
    for result in results:
        key = result["device_id"]
        health = status["device_health"][key]
        source = result.get("used_source") or {}
        messages = []
        previous = prior.get("device_health", {}).get(key, {}).get("firmware_fingerprint")
        if previous:
            health["firmware_fingerprint"] = previous
        primary = next((s for s in health.get("source_health", []) if s["index"] == 0), None)
        if primary and primary["consecutive_failures"] >= 3:
            messages.append(f"Review: primary failed {primary['consecutive_failures']} consecutive checks")
        if result.get("verification"):
            saved = f" (checked {result['comparison_utc']})" if result.get("comparison_utc") else ""
            messages.append(f"Secondary verification: {result['verification']}{saved}")
        if result.get("used_source_index") and result["status"] in HEALTHY:
            attempts = result.get("previous_attempts", [])
            if attempts and attempts[0]["status"] == "ok":
                messages.append("Secondary source used for release details")
            else:
                messages.append(f"Fallback {result['used_source_index']} used ({source.get('type')})")
            for index, attempt in enumerate(attempts):
                label = "primary" if not index else f"fallback {index}"
                reason = " ".join(attempt["reason"].split())[:200]
                messages.append(f"{label} {attempt['status']}: {reason}".rstrip(": "))
        if health["status"] == "manual_fallback" or source.get("manual_verified_utc"):
            messages.append(manual_review(source.get("manual_verified_utc"), status["last_run_utc"]))

        try:
            if source.get("type") == "apple_support":
                comparison = apple.compare_cached_feeds(source)
                if comparison:
                    messages.append(comparison)
            elif source.get("type") in DOWNLOAD_EVIDENCE:
                review_downloads(result, names[key], health, previous, messages)
        except Exception as exc:
            # Optional evidence must never prevent other devices from publishing.
            messages.append(f"Comparison unavailable ({type(exc).__name__})")
        if messages:
            findings[key] = messages
    return findings
