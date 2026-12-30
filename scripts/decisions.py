"""Pure release publication policy for full scans and device edits."""

from dataclasses import dataclass
from enum import StrEnum

from models import Release, ScanResult
from releases import get_latest_active_release, prepare_release_update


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
    if status not in {"ok", "ok_empty"}:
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
