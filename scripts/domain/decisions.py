"""Pure release publication policy for full scans and device edits."""

import re
from dataclasses import dataclass
from enum import StrEnum

from domain.health import HEALTHY, build_sync_status
from domain.models import Release, ScanPlan, ScanResult
from domain.releases import get_latest_active_release, prepare_release_update


class Action(StrEnum):
    UPDATE = "update"
    METADATA = "metadata"
    UNCHANGED = "unchanged"
    REVIEW = "review"
    REJECT = "reject"


@dataclass(frozen=True)
class Decision:
    action: Action
    releases: list[Release]
    reason: str = ""


def version(releases: list[Release]) -> str:
    latest = get_latest_active_release(releases)
    return latest["version"] if latest else ""


def decide_release(current: list[Release], result: ScanResult, source: dict | None) -> Decision:
    status = result["status"]
    if result.get("verification") == "conflict":
        return Decision(Action.REVIEW, current, result["reason"])
    if status not in HEALTHY:
        return Decision(Action.REJECT, current, result["reason"])
    accepted, reason, merged = prepare_release_update(
        current, result["releases"], result.get("used_source", source), status
    )
    if not accepted:
        return Decision(Action.REJECT, current, reason)
    if merged == current:
        return Decision(Action.UNCHANGED, current)
    if version(merged) == version(current):
        return Decision(Action.METADATA, merged)
    return Decision(Action.UPDATE, merged)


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


def plan_updates(payload: dict, results: list[ScanResult], *, now: str) -> ScanPlan:
    """Reduce a complete batch without modifying the input snapshot or observations."""
    sources = payload["sources"]
    index = payload["firmware_index"].copy()
    plan = ScanPlan({**payload, "sources": sources.copy(), "firmware_index": index}, [])
    expected = sources["device_sources"]
    if len(results) != len(expected) or {r["device_id"] for r in results} != expected.keys():
        raise ValueError("Expected exactly one scan result per tracked device")

    for observation in results:
        result = observation.copy()
        key = result["device_id"]
        current = index.get(key, {}).get("releases", [])
        decision = decide_release(current, result, expected[key])
        if decision.action in {Action.UPDATE, Action.METADATA}:
            index[key] = {"releases": decision.releases}
            changes = plan.updates if decision.action == Action.UPDATE else plan.metadata
            changes.append(key)
        elif result["status"] in HEALTHY and decision.action in {Action.REVIEW, Action.REJECT}:
            result.update(status="guardrail_rejected", reason=decision.reason)

        if current and result["source_type"] != "static" and should_fail_on_source_regression(
            result["status"], result["reason"]
        ):
            plan.regressions.append(key)
        plan.results.append(result)

    plan.payload["sources"]["sync_status"] = build_sync_status(plan.results, sources.get("sync_status"), now=now)
    return plan
