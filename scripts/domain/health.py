"""Source health shared by scheduled scans and single-device edits."""

from datetime import datetime, timezone
from typing import Any

HEALTHY = {"ok", "ok_empty"}
STATUSES = ("ok", "ok_empty", "no_entries", "error", "transient_error",
            "guardrail_rejected", "missing_source", "manual_fallback")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_device_health(result: dict[str, Any], prior: dict[str, Any], run_now: str) -> dict[str, Any]:
    status = str(result.get("status") or "")
    vendor = str(result.get("vendor") or "unknown")
    manual = status in HEALTHY and vendor == "static" and bool(result.get("used_source_index"))
    healthy = status in HEALTHY and not manual
    health = {
        "vendor": vendor,
        "status": status,
        "last_success_utc": run_now if healthy else str(prior.get("last_success_utc") or ""),
        "consecutive_failures": 0 if healthy else int(prior.get("consecutive_failures", 0) or 0) + 1,
        "last_error_type": "" if healthy else status,
        "last_error_reason": "" if healthy else str(result.get("reason") or ""),
    }
    if result.get("source_health"):
        health["source_health"] = result["source_health"]
        health["selected_index"] = result["used_source_index"]
        if result.get("conflicting_sources"):
            health["conflicting_sources"] = result["conflicting_sources"]
        if result.get("verification"):
            health["verification"] = result["verification"]
    if manual:
        attempts = result["previous_attempts"]
        health.update(
            status="manual_fallback",
            last_error_type="automatic_check_failed",
            manual_verified_utc=result["used_source"].get("manual_verified_utc", ""),
            last_error_reason=attempts[-1]["reason"],
        )
    return health


def refresh_totals(status: dict, *, full_scan: bool) -> None:
    """Derive counts from final device states. Only full scans advance vendor history."""
    counts = dict.fromkeys(STATUSES, 0)
    vendors = {}
    for key, device in status["device_health"].items():
        state = device["status"]
        counts[state] = counts.get(state, 0) + 1
        vendor = device.get("vendor", "unknown")
        if vendor == "static":
            continue
        entry = vendors.setdefault(vendor, {"ok_count": 0, "issues": [], "transient_count": 0})
        if state in HEALTHY:
            entry["ok_count"] += 1
        elif state == "transient_error":
            entry["transient_count"] += 1
        else:
            entry["issues"].append({"device_id": key, "status": state, "reason": device.get("last_error_reason", "")})

    for vendor, entry in vendors.items():
        prior = status.get("vendor_health", {}).get(vendor, {})
        issues = entry["issues"]
        failed = bool(issues or entry["transient_count"])
        entry["status"] = "issue" if issues else ("transient_issue" if failed else "ok")
        entry["last_error_type"] = issues[0]["status"] if issues else ("transient_error" if failed else "")
        entry["last_success_utc"] = prior.get("last_success_utc", "")
        entry["consecutive_failures"] = 0
        if failed:
            entry["consecutive_failures"] = int(prior.get("consecutive_failures") or 0) + int(full_scan)
        elif full_scan:
            entry["last_success_utc"] = status["last_run_utc"]

    status["vendor_health"] = vendors
    status["health_counts"] = counts
    status["max_issue_streak_days"] = max(status["issue_streaks"].values(), default=0)


def build_sync_status(results: list[dict], prior_sync_status: dict | None = None, *, now: str | None = None) -> dict:
    prior = prior_sync_status or {}
    now = now or utc_now()
    status = {
        "last_run_utc": now,
        "device_health": {},
        "vendor_health": prior.get("vendor_health", {}),
        "issues": [],
        "transient_issues": [],
        "issue_streaks": {},
    }
    for result in results:
        key = result["device_id"]
        previous = prior.get("device_health", {}).get(key, {})
        device = build_device_health(result, previous, now)
        status["device_health"][key] = device
        state, vendor = device["status"], device["vendor"]
        if state in HEALTHY or state == "manual_fallback":
            continue
        issue = {"vendor": vendor, "device_id": key, "status": state, "reason": device["last_error_reason"]}
        if state == "transient_error":
            status["transient_issues"].append(issue)
        elif vendor != "static":
            streak_key = f"{vendor}:{key}"
            try:
                previous = int(prior.get("issue_streaks", {}).get(streak_key, 0))
                last = prior.get("last_run_utc")
                elapsed = 1
                if last:
                    today = datetime.fromisoformat(now).astimezone(timezone.utc).date()
                    elapsed = (today - datetime.fromisoformat(last).astimezone(timezone.utc).date()).days
                days = previous + max(0, elapsed) if previous > 0 else 1
            except (TypeError, ValueError):
                days = 1
            status["issue_streaks"][streak_key] = days
            status["issues"].append({**issue, "streak_days": days})
    refresh_totals(status, full_scan=True)
    return status


def update_health(payload: dict, device_id: str, result: dict | None) -> None:
    """Refresh only this device; do not count another scan for untouched devices."""
    status = payload["sources"].get("sync_status")
    if not status:
        return
    health = status.setdefault("device_health", {})
    prior = health.pop(device_id, {})
    for key in ("issues", "transient_issues"):
        status[key] = [i for i in status.get(key, []) if i.get("device_id") != device_id]
    status["issue_streaks"] = {k: v for k, v in status.get("issue_streaks", {}).items() if not k.endswith(":" + device_id)}
    if result:
        health[device_id] = build_device_health(result, prior, utc_now())
    refresh_totals(status, full_scan=False)
