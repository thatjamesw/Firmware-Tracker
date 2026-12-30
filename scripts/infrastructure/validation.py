"""Offline checks for the tracker data shared by scans, management and CI."""

import json
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from domain.models import list_tracked_devices
from domain.health import refresh_totals
from domain.releases import release_identity
from sources.registry import validate_source

DATA_FILE = Path(__file__).resolve().parents[2] / "data/devices.json"
SCHEMA_FILE = DATA_FILE.with_name("devices.schema.json")
FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def valid_timestamp(value):
    # jsonschema's optional RFC 3339 package isn't installed on the runners.
    return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None


SCHEMA = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FORMATS)


def validate_payload_schema(payload: dict) -> None:
    VALIDATOR.validate(payload)


def validate_data(payload: dict) -> None:
    validate_payload_schema(payload)
    tracked = list_tracked_devices(payload).keys()
    sources = payload["sources"]["device_sources"]
    if tracked != sources.keys():
        raise ValueError(f"Device/source mismatch: {sorted(tracked ^ sources.keys())}")
    for key, source in sources.items():
        try:
            validate_source(source)
            fallbacks = [source["fallback_source"]] if "fallback_source" in source else source.get("fallback_sources", [])
            for fallback in fallbacks:
                if "fallback_source" in fallback or "fallback_sources" in fallback:
                    raise ValueError("Nested fallbacks are unsupported")
                validate_source(fallback)
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from exc

    for key, record in payload["firmware_index"].items():
        if key not in tracked:
            raise ValueError(f"Untracked firmware: {key}")
        versions = [release_identity(r) for r in record["releases"]]
        if len(set(versions)) != len(versions):
            raise ValueError(f"{key}: duplicate firmware version")

    status = payload["sources"].get("sync_status")
    if status:
        referenced = set(status["device_health"])
        referenced.update(i["device_id"] for i in status["issues"] + status["transient_issues"])
        referenced.update(k.partition(":")[2] for k in status["issue_streaks"])
        if referenced - tracked:
            raise ValueError(f"Untracked health records: {sorted(referenced - tracked)}")
        expected = status.copy()
        refresh_totals(expected, full_scan=False)
        for key in ("health_counts", "vendor_health", "max_issue_streak_days"):
            if status[key] != expected[key]:
                raise ValueError(f"Inconsistent sync_status.{key}")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError(f"Invalid JSON number: {value}")


def parse_data(text: str | bytes) -> dict:
    payload = json.loads(text, object_pairs_hook=unique_keys, parse_constant=invalid_constant)
    validate_data(payload)
    return payload
