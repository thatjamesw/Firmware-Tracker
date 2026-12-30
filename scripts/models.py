"""JSON contracts shared by adapters, scan policy and persistence."""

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
    used_fallback: NotRequired[bool]
    previous_attempts: NotRequired[list[Attempt]]
    fallback_reason: NotRequired[str]
    source_health: NotRequired[list[dict]]
    verification: NotRequired[str]
    comparison_utc: NotRequired[str]
    conflicting_sources: NotRequired[list[str]]
    timing: NotRequired[dict[str, float]]
