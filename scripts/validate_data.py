"""Offline checks for the tracker data shared by scans, management and CI."""

import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from jsonschema import Draft202012Validator, FormatChecker

from health import refresh_totals
from releases import release_identity
from sources import SOURCE_VENDOR
from sources.apple import AIRPODS_URL
from sources.merlin import RELEASE_FEED_URL as MERLIN_RELEASE_FEED_URL
from sources.pihole import RELEASES_URL as PIHOLE_RELEASES_URL

DATA_FILE = Path(__file__).resolve().parents[1] / "data/devices.json"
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


VENDOR_DOMAINS = {
    "dji_downloads": ("dji.com",),
    "sony_cscs": ("sony.com", "sony.co.uk", "sony.co.jp", "alphauniverse.com"),
    "godox_listing": ("godox.com",),
    "final_cut_downloads": ("itunes.apple.com",),
    "apple_support": ("apple.com",),
    "epson_downloads": ("epson.eu", "epson.co.uk"),
    "epson_japan_firmware": ("epson.jp",),
    "resolve_downloads": ("blackmagicdesign.com",),
    "lightroom_downloads": ("helpx.adobe.com",),
    "calibrite_downloads": ("calibrite.com",),
    "atomos_support": ("atomos.com",),
    "bambu_wiki": ("bambulab.com",),
    "tplink_downloads": ("tp-link.com",),
    "playstation_support": ("playstation.com",),
    "pihole_releases": ("github.com",),
    "byd_release_notes": ("byd.no", "bydauto.dk"),
    "merlin_releases": ("sourceforge.net",),
}

def validate_source(source: dict) -> None:
    kind = source.get("type")
    if kind not in SOURCE_VENDOR:
        raise ValueError("Unknown source type")
    url = source.get("url") or source.get("page_url", "")
    if not url and ((kind == "sony_cscs" and source.get("mdl")) or (kind == "static" and source.get("release"))):
        return
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Use an official HTTPS support/download page without credentials")
    if kind != "static" and not (kind == "apple_support" and url == AIRPODS_URL and source.get("kind") == "airpods"):
        host = parsed.hostname.lower()
        if not any(host == d or host.endswith("." + d) for d in VENDOR_DOMAINS[kind]):
            raise ValueError(f"Use an official {SOURCE_VENDOR[kind]} domain for this source")
    if kind == "pihole_releases" and not PIHOLE_RELEASES_URL.fullmatch(url):
        raise ValueError("Use the official GitHub releases page for Pi-hole Core, Web or FTL")
    if kind == "merlin_releases" and not MERLIN_RELEASE_FEED_URL.fullmatch(url):
        raise ValueError("Use the Asuswrt-Merlin RSS feed for the exact model's Release folder")
    fields = {
        "sony_cscs": ("mdl",), "godox_listing": ("title_contains",),
        "apple_support": ("kind",), "epson_downloads": ("kind", "os"),
        "bambu_wiki": ("series",), "tplink_downloads": ("model", "hardware_version"),
    }
    for field in fields.get(kind, ()):
        if not source.get(field):
            raise ValueError(f"{kind} needs {field}; fill in the model or variant field")
    if kind == "atomos_support" and not (source.get("model") or source.get("article_id")):
        raise ValueError("atomos_support needs model; use the exact product heading, for example Ninja V")
    if kind == "apple_support":
        if source["kind"] not in {"ios", "macos", "watchos", "airpods", "homepod"}:
            raise ValueError("Apple variant must be ios, macos, watchos, airpods, or homepod")
        if source["kind"] == "airpods" and not source.get("model"):
            raise ValueError("AirPods needs the exact model name from Apple's firmware matrix")


def list_tracked_devices(payload: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for category in payload.get("categories", {}).values():
        for device_id, device_name in category.get("devices", {}).items():
            if device_id in out:
                raise ValueError(f"{device_id} appears in multiple categories")
            out[device_id] = device_name
    return out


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


def parse_data(text: str) -> dict:
    payload = json.loads(text, object_pairs_hook=unique_keys, parse_constant=invalid_constant)
    validate_data(payload)
    return payload


if __name__ == "__main__":
    data = parse_data(DATA_FILE.read_text(encoding="utf-8"))
    print(f"Validated {len(list_tracked_devices(data))} tracked devices.")
