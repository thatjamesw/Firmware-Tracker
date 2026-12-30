from __future__ import annotations

import re
import urllib.parse
from typing import Any

from .common import download_paths, html_to_text, normalize_space, parse_human_date_to_iso
from infrastructure.http import cached_response, fetch_bytes
from domain.releases import make_release_candidate, resolve_release_candidates, version_sort_key


def resolve_hardware_version_url(url: str, hardware_version: str) -> str:
    clean_hw = hardware_version.strip().lower()
    if not clean_hw:
        return url

    parsed = urllib.parse.urlparse(url)
    if re.search(rf"/{re.escape(clean_hw)}/?$", parsed.path, re.I):
        return url

    path = parsed.path.rstrip("/") + f"/{clean_hw}/"
    return urllib.parse.urlunparse(parsed._replace(path=path))


def sync_tplink_downloads(source: dict[str, Any], timeout: int) -> list[dict[str, Any]]:
    url = source["url"]
    model = str(source.get("model") or "").strip()
    hardware_version = str(source.get("hardware_version") or "").strip()
    fetch_url = resolve_hardware_version_url(url, hardware_version)

    html = fetch_bytes(fetch_url, timeout=timeout).decode("utf-8", errors="replace")
    text = html_to_text(html)
    escaped_model = re.escape(model) if model else r"[A-Za-z0-9 ]+"
    escaped_hw = re.escape(hardware_version) if hardware_version else r"V[0-9][0-9A-Za-z.]*"
    firmware_heading = re.compile(
        rf"({escaped_model}\([^)]+\)_{escaped_hw}_[0-9][0-9A-Za-z.\-]*\s+Build\s+[0-9]{{8}})",
        re.I,
    )
    candidates: list[dict[str, Any]] = []

    matches = list(firmware_heading.finditer(text))
    for idx, match in enumerate(matches):
        heading = normalize_space(match.group(1))
        next_start = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        block = text[match.end() : next_start]
        version_match = re.search(
            rf"_{escaped_hw}_([0-9][0-9A-Za-z.\-]*)\s+Build\s+([0-9]{{8}})",
            heading,
            re.I,
        )
        if not version_match:
            continue

        version = version_match.group(1)
        build = version_match.group(2)
        date_match = re.search(r"Published Date:\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", block, re.I)
        release_date = parse_human_date_to_iso(date_match.group(1)) if date_match else ""

        note_parts: list[str] = []
        for section_name in (
            "New Features/Enhancements",
            "Bug Fixes",
            "Modifications and Bug Fixes",
            "Note",
        ):
            section_match = re.search(
                rf"{re.escape(section_name)}:\s*(.*?)(?=\s+(?:New Features/Enhancements|Bug Fixes|Modifications and Bug Fixes|Note|{escaped_model}\([^)]+\)_{escaped_hw}_[0-9]|##|\Z))",
                block,
                re.I | re.S,
            )
            if section_match:
                note_parts.append(f"{section_name}: {normalize_space(section_match.group(1))}")

        note = " ".join(note_parts).strip()
        if not note:
            note = "Official TP-Link firmware listing"
        note = f"{note} Build: {build}"

        candidates.append(
            make_release_candidate(
                version=f"{version} Build {build}",
                released_time=release_date,
                note=note,
                evidence_type="tplink_download_item",
                evidence_text=heading,
                source_url=fetch_url,
                confidence=0.9 if release_date else 0.78,
                rank=86,
            )
        )

    return resolve_release_candidates(candidates, source)


def download_evidence(source: dict, _name: str, latest: dict | None):
    model, hw = source.get("model"), source.get("hardware_version")
    if not model or not hw:
        return set(), set()
    data = cached_response(resolve_hardware_version_url(source["url"], hw))
    if not data:
        return set(), set()
    # On a hardware-specific Deco page, newer ZIPs omit the model and
    # truncate the eight-digit build to its six-digit date.
    prefix = re.escape(model).replace(r"\ ", r"[ _-]*")
    prefix = rf"{prefix}(?:\([a-z]+\))?[ _-]+{re.escape(hw)}"
    if model.lower().startswith("deco "):
        prefix = rf"(?:{prefix}|Deco)"
    pattern = re.compile(
        rf"^{prefix}[ _-]+(\d+(?:\.\d+){{1,3}})[ _-]+(?:Build[ _-]*)?(\d{{6}}(?:\d{{2}})?)\.zip$", re.I)
    paths, versions = set(), set()
    for path in download_paths(data.decode(errors="replace")):
        match = pattern.match(path.rsplit("/", 1)[-1])
        if match:
            paths.add(path)
            versions.add(f"{match[1]} Build {match[2]}")
    # Treat a matching date-only filename as consistent with the parsed build.
    if latest and versions and max(versions, key=version_sort_key) == latest["version"][:-2]:
        versions.add(latest["version"])
    return paths, versions
