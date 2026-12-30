"""JSON contracts shared by adapters, scan policy and persistence."""

from dataclasses import dataclass, field
from typing import Any, NotRequired, TypedDict


class Evidence(TypedDict):
    type: str
    text: str
    source_url: str


class Release(TypedDict):
    version: str
    released_time: str
    release_note: dict[str, str]
    active: bool
    arb: NotRequired[Any]
    date_precision: NotRequired[str]
    evidence: NotRequired[Evidence]
    confidence: NotRequired[float]


class Attempt(TypedDict):
    status: str
    reason: str


class ScanResult(TypedDict):
    device_id: str
    vendor: str
    source_type: str
    status: str
    reason: str
    releases: list[Release]
    used_source: NotRequired[dict[str, Any]]
    used_source_index: NotRequired[int]
    previous_attempts: NotRequired[list[Attempt]]
    source_health: NotRequired[list[dict]]
    verification: NotRequired[str]
    comparison_utc: NotRequired[str]
    conflicting_sources: NotRequired[list[str]]
    not_listed: NotRequired[bool]
    timing: NotRequired[dict[str, float]]


def fallback_sources(source: dict) -> list[dict]:
    """Read either supported configuration form in priority order."""
    if "fallback_source" in source:
        return [source["fallback_source"]]
    return source.get("fallback_sources", [])


def list_tracked_devices(payload: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for category in payload.get("categories", {}).values():
        for device_id, device_name in category.get("devices", {}).items():
            if device_id in out:
                raise ValueError(f"{device_id} appears in multiple categories")
            out[device_id] = device_name
    return out


@dataclass
class ScanPlan:
    payload: dict
    results: list[ScanResult]
    updates: list[str] = field(default_factory=list)
    metadata: list[str] = field(default_factory=list)
    regressions: list[str] = field(default_factory=list)

    @property
    def status(self) -> dict:
        return self.payload["sources"]["sync_status"]
