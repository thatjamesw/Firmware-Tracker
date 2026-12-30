#!/usr/bin/env python3
"""Generate browser-ready firmware index assets from data/devices.json."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from domain.releases import get_latest_active_release

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "devices.json"
OUTPUT_DIR = ROOT / "docs" / "devices"
SUMMARY_FILE = ROOT / "docs" / "FIRMWARE_SUMMARY.md"

def build_device_download_pages(device_sources: dict) -> dict:
    pages = {}
    for device_id, source in device_sources.items():
        if not isinstance(source, dict):
            continue
        page = source.get("page_url") or source.get("url") or ""
        if not page and source.get("type") == "sony_cscs" and source.get("mdl"):
            mdl = source["mdl"]
            lang = source.get("lang", "en")
            area = source.get("area", "us")
            page = f"https://support.d-imaging.sony.co.jp/www/cscs/firm/?mdl={mdl}&lang={lang}&area={area}"
        pages[device_id] = page
    return pages


def build_device_source_types(device_sources: dict) -> dict:
    out = {}
    for device_id, source in device_sources.items():
        if not isinstance(source, dict):
            continue
        out[device_id] = str(source.get("type") or "")
    return out


def age_days(released_time: str, now=None) -> int | None:
    try:
        dt = datetime.fromisoformat(released_time)
    except ValueError:
        return None
    now = (now or datetime.now(timezone.utc)).replace(hour=0, minute=0, second=0, microsecond=0)
    rel = dt.replace(tzinfo=timezone.utc)
    return max(0, (now - rel).days)


def format_age(days: int | None) -> str:
    if days is None:
        return "-"
    if days == 0:
        return "today"
    if days == 1:
        return "1 day"
    if days < 30:
        return f"{days} days"
    months = days // 30
    if days < 365:
        return f"{months} month{'s' if months != 1 else ''}"
    years = days // 365
    return f"{years} year{'s' if years != 1 else ''}"


def build_issue_map(sync_status: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for issue in sync_status.get("issues", []):
        if not isinstance(issue, dict):
            continue
        device_id = str(issue.get("device_id") or "")
        if not device_id:
            continue
        reason = str(issue.get("reason") or issue.get("status") or "issue")
        out[device_id] = reason
    return out


def generate_summary_markdown(payload: dict, now=None) -> str:
    now = now or datetime.now(timezone.utc)
    categories = payload.get("categories", {})
    firmware_index = payload.get("firmware_index", {})
    sources = payload.get("sources", {})
    device_sources = sources.get("device_sources", {})
    sync_status = sources.get("sync_status", {})
    issue_map = build_issue_map(sync_status)
    device_health = sync_status.get("device_health", {})

    rows: list[dict[str, str]] = []
    for category in categories.values():
        category_title = str(category.get("title") or "")
        devices = category.get("devices", {})
        if not isinstance(devices, dict):
            continue
        for device_id, device_name in devices.items():
            source = device_sources.get(device_id, {})
            source_type = str(source.get("type") or "")
            if source_type == "static":
                continue
            releases = (
                firmware_index.get(device_id, {}).get("releases", [])
                if isinstance(firmware_index.get(device_id, {}), dict)
                else []
            )
            latest = get_latest_active_release(releases if isinstance(releases, list) else [])
            if latest:
                if latest.get("evidence", {}).get("type") == "epson_japan_firmware":
                    source_type = "epson_japan_firmware"
                version = str(latest.get("version") or "-")
                released = str(latest.get("released_time") or "-")
                age = format_age(age_days(released, now))
            else:
                version = "-"
                released = "-"
                age = "-"
            health = device_health.get(device_id, {}) if isinstance(device_health, dict) else {}
            health = health if isinstance(health, dict) else {}
            status = "manually verified" if health.get("status") == "manual_fallback" else issue_map.get(device_id, "ok")
            rows.append(
                {
                    "category": category_title,
                    "device": str(device_name),
                    "version": version,
                    "released": released,
                    "age": age,
                    "source": source_type or "-",
                    "status": status,
                }
            )

    rows.sort(key=lambda r: (r["category"].lower(), r["device"].lower()))

    lines = [
        "# Firmware Summary",
        "",
        f"Generated (UTC): {now.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "",
        "| Category | Device | Latest | Released | Age | Source | Status |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['category']} | {row['device']} | {row['version']} | {row['released']} | {row['age']} | {row['source']} | {row['status']} |"
        )
    lines.append("")
    return "\n".join(lines)


def browser_status(status: dict) -> dict:
    """Publish only fields used by the tracker. Keep scan history in devices.json."""
    summary = {key: status[key] for key in ("last_run_utc", "issues", "max_issue_streak_days") if key in status}
    devices = {}
    fields = ("status", "last_success_utc", "last_error_reason", "manual_verified_utc", "selected_index", "verification")
    for device_id, health in status.get("device_health", {}).items():
        device = {key: health[key] for key in fields if key in health}
        endpoints = []
        for source in health.get("source_health", []):
            keys = ["index", "type", "status", "checked_utc", "comparison"]
            if source["index"] == 0 and source.get("consecutive_failures"):
                keys.extend(("consecutive_failures", "reason"))
            endpoints.append({key: source[key] for key in keys if key in source})
        if endpoints:
            device["source_health"] = endpoints
        devices[device_id] = device
    summary["device_health"] = devices
    return summary


def render_assets(payload: dict, now=None) -> dict[Path, str]:
    categories = payload.get("categories", {})
    firmware_index = payload.get("firmware_index", {})
    sources = payload.get("sources", {})
    device_sources = sources.get("device_sources", {})
    sync_status = sources.get("sync_status", {})
    device_download_pages = build_device_download_pages(device_sources)
    device_source_types = build_device_source_types(device_sources)

    categories_js = "// Auto-generated categories index\n\nconst CATEGORIES = "
    categories_js += json.dumps(categories, ensure_ascii=True, separators=(",", ":"))
    categories_js += ";\n"

    index_js = "// Auto-generated firmware index\n\nconst FIRMWARE_INDEX = "
    index_js += json.dumps(firmware_index, ensure_ascii=True, separators=(",", ":"))
    index_js += ";\n"

    config_js = "// Auto-generated UI config\n\nconst TRACKER_CONFIG = "
    config_js += json.dumps(
        {
            "device_download_pages": device_download_pages,
            "device_source_types": device_source_types,
            "source_sync_status": browser_status(sync_status),
        },
        ensure_ascii=True,
        separators=(",", ":"),
    )
    config_js += ";\n"

    return {
        OUTPUT_DIR / "categories.js": categories_js,
        OUTPUT_DIR / "index.js": index_js,
        OUTPUT_DIR / "config.js": config_js,
        SUMMARY_FILE: generate_summary_markdown(payload, now),
    }


def main() -> None:
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for path, content in render_assets(payload).items():
        path.write_text(content, encoding="utf-8")
        print(f"Generated {path}")


if __name__ == "__main__":
    main()
