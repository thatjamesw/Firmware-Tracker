from __future__ import annotations

import json
import re
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
from typing import Any

from infrastructure.http import parse_once
from .common import html_to_text, parse_human_date_to_iso, parse_html
from infrastructure.http import APPLE_CATALOGUE, cached_response, fetch_bytes
from domain.models import fallback_sources
from domain.releases import compare_versions, make_release_candidate, resolve_release_candidates


DATE_RE = re.compile(r"\b([0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})\b")


def extract_row_release_date(html: str, kind: str, latest_version: str) -> str:
    latest_escaped = re.escape(latest_version)
    token_patterns = {
        "ios": re.compile(rf"\biOS\s+{latest_escaped}(?![0-9A-Za-z.\-])", re.I),
        "macos": re.compile(rf"\bmacOS(?:\s+[^\W\d_]+)*\s+{latest_escaped}(?![0-9A-Za-z.\-])", re.I),
        "watchos": re.compile(rf"\bwatchOS\s+{latest_escaped}(?![0-9A-Za-z.\-])", re.I),
    }
    token_pattern = token_patterns.get(kind)
    if token_pattern is None:
        return ""

    soup = parse_html(html)
    searchable_blocks = [*soup.find_all("tr"), *soup.find_all(["li", "p"])]

    for block in searchable_blocks:
        row_text = block.get_text(" ", strip=True)
        if not token_pattern.search(row_text):
            continue
        date_match = DATE_RE.search(row_text)
        if not date_match:
            continue
        date_iso = parse_human_date_to_iso(date_match.group(1))
        if date_iso:
            return date_iso
    return ""


def extract_table_release_candidates(html: str, kind: str, source_url: str) -> list[dict[str, Any]]:
    version_patterns = {
        "ios": re.compile(r"\biOS\s+([0-9][0-9A-Za-z.\-]*)", re.I),
        "macos": re.compile(r"\bmacOS(?:\s+[^\W\d_]+)*\s+([0-9][0-9A-Za-z.\-]*)", re.I),
        "watchos": re.compile(r"\bwatchOS\s+([0-9][0-9A-Za-z.\-]*)", re.I),
    }
    version_pattern = version_patterns.get(kind)
    if version_pattern is None:
        return []

    candidates: list[dict[str, Any]] = []
    for row in parse_html(html).find_all("tr"):
        row_text = row.get_text(" ", strip=True)
        version_match = version_pattern.search(row_text)
        if not version_match:
            continue
        date_match = DATE_RE.search(row_text)
        date_iso = parse_human_date_to_iso(date_match.group(1)) if date_match else ""
        candidates.append(
            make_release_candidate(
                version=version_match.group(1),
                released_time=date_iso,
                note=f"Official Apple security release table listing for {kind}.",
                evidence_type="apple_security_release_table",
                evidence_text=row_text,
                source_url=source_url,
                confidence=0.88 if date_iso else 0.78,
                rank=84,
            )
        )
    return candidates


LOOKUP_URL = APPLE_CATALOGUE
RSS_URL = "https://developer.apple.com/news/releases/rss/releases.rss"
AIRPODS_URL = "https://api.appledb.dev/ios/Bluetooth%20Headset%20Firmware/main.json"


def lookup_candidates(data: bytes, source: dict[str, Any]) -> list[dict[str, Any]]:
    kind = source["kind"]
    # Apple's iOS bucket also includes iPads, watches, Apple TVs and HomePods.
    bucket = "macOS" if kind == "macos" else "iOS"
    candidates = []
    for asset in parse_once(json.loads, data)["PublicAssetSets"][bucket]:
        devices = asset.get("SupportedDevices", [])
        if kind == "homepod":
            if not source.get("device_identifier") or source["device_identifier"] not in devices:
                continue
        elif kind in {"ios", "watchos"}:
            prefix = "iPhone" if kind == "ios" else "Watch"
            if not any(device.startswith(prefix) for device in devices):
                continue
        elif kind != "macos":
            return []
        version = asset.get("ProductVersion", "")
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", version) or not asset.get("PostingDate"):
            continue
        candidates.append(make_release_candidate(
            version=version, released_time=asset["PostingDate"],
            note="Listed in Apple's public software update catalogue.",
            evidence_type="apple_public_asset", evidence_text=f"{kind} {version} {asset.get('Build', '')}",
            source_url=LOOKUP_URL, confidence=0.99,
        ))
    return candidates


def rss_candidates(data: bytes, kind: str) -> list[dict[str, Any]]:
    if kind not in {"ios", "macos", "watchos"}:
        return []
    # Match the entire stable title to exclude beta, RC and other platforms.
    pattern = re.compile(rf"{kind} ([0-9]+(?:\.[0-9]+){{1,2}}) \([0-9]+[A-Z][0-9]+\)", re.I)
    candidates = []
    for item in parse_once(ElementTree.fromstring, data).findall("./channel/item"):
        title = item.findtext("title", "").strip()
        match = pattern.fullmatch(title)
        if not match:
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", "")).date().isoformat()
        except ValueError:
            continue
        candidates.append(make_release_candidate(
            version=match[1], released_time=published, note=title,
            evidence_type="apple_developer_rss", evidence_text=title,
            source_url=RSS_URL, confidence=0.99,
        ))
    return candidates


def airpods_version(html: str, model: str) -> str:
    match = re.search(rf"{re.escape(model)}\s*:\s*([0-9A-Za-z.\-]+)", html_to_text(html), re.I)
    return match[1] if match else ""


def airpods_candidates(data: bytes, source: dict[str, Any]) -> list[dict[str, Any]]:
    if source.get("model") != "AirPods Pro 3":
        return []
    candidates = []
    for row in json.loads(data):
        if row.get("beta") or row.get("rc") or row.get("withdrawn"):
            continue
        if not {"AirPodsPro1,3-left", "AirPodsPro1,3-right"}.issubset(row.get("deviceMap", [])):
            continue
        build = row.get("build", "")
        if not re.fullmatch(r"[0-9]+[A-Z][0-9]+", build) or not row.get("released"):
            continue
        candidates.append(make_release_candidate(
            version=build, released_time=row["released"], note="AirPods Pro 3 firmware listed by AppleDB.",
            evidence_type="appledb_headset", evidence_text=f"AirPods Pro 3 {build}",
            source_url=AIRPODS_URL, confidence=0.85,
        ))
    return candidates


def sync_apple_support(source: dict[str, Any], timeout: int) -> list[dict[str, Any]]:
    kind = str(source.get("kind") or "").lower()
    url = source.get("url")
    if not isinstance(url, str) or not url:
        return []

    data = fetch_bytes(url, timeout=timeout)
    if url == LOOKUP_URL:
        return resolve_release_candidates(lookup_candidates(data, source), source)
    if url == RSS_URL:
        return resolve_release_candidates(rss_candidates(data, kind), source)
    if url == AIRPODS_URL and kind == "airpods":
        releases = resolve_release_candidates(airpods_candidates(data, source), source)
        # AppleDB supplies per-build dates. Only publish builds Apple confirms.
        if not releases:
            return []
        for backup in fallback_sources(source):
            article_url = backup.get("url", "")
            if backup.get("type") == "apple_support" and article_url.startswith("https://support.apple.com/"):
                article = fetch_bytes(article_url, timeout=timeout).decode("utf-8", errors="replace")
                return releases if airpods_version(article, source["model"]) == releases[0]["version"] else []
        return []

    html = data.decode("utf-8", errors="replace")

    if kind in {"ios", "macos", "watchos"}:
        phrase_map = {
            "ios": r"The latest version of iOS(?: and iPadOS)? is\s+([0-9][0-9A-Za-z.\-]*)",
            "macos": r"The latest version of macOS is\s+([0-9][0-9A-Za-z.\-]*)",
            "watchos": r"The latest version of watchOS is\s+([0-9][0-9A-Za-z.\-]*)",
        }
        latest_match = re.search(phrase_map[kind], parse_html(html).get_text(" ", strip=True), re.I)
        latest_version = latest_match.group(1).strip().rstrip(".") if latest_match else ""
        if not latest_version:
            return resolve_release_candidates(extract_table_release_candidates(html, kind, url), source)

        latest_release_date = extract_row_release_date(html, kind, latest_version)

        # Published date is the article date and can change without a new OS release.
        if not latest_release_date and bool(source.get("fallback_to_published_date")):
            latest_release_date = extract_published_date(html)

        candidates = [
            make_release_candidate(
                version=latest_version,
                released_time=latest_release_date,
                note=f"Official Apple support latest {kind} version listing.",
                evidence_type="apple_latest_phrase",
                evidence_text=latest_match.group(0),
                source_url=url,
                confidence=0.9 if latest_release_date else 0.82,
                rank=90,
            )
        ]
        return resolve_release_candidates(candidates, source)

    if kind == "homepod":
        for heading in parse_html(html).find_all("h2"):
            match = re.fullmatch(r"HomePod Software Version ([0-9]+(?:\.[0-9]+)*)", heading.get_text(" ", strip=True), re.I)
            if not match:
                continue
            # The article publication date is not the release date of its newest version.
            return resolve_release_candidates([
                make_release_candidate(
                    version=match.group(1),
                    released_time="",
                    note="Official Apple HomePod software update listing. See the source page for release notes.",
                    evidence_type="apple_homepod_heading",
                    evidence_text=match.group(0),
                    source_url=url,
                    confidence=0.82,
                    rank=86,
                )
            ], source)
        return []

    if kind == "airpods":
        model = str(source.get("model") or "").strip()
        if not model:
            return []

        version = airpods_version(html, model)
        if not version:
            return []

        release_date = extract_published_date(html)

        return resolve_release_candidates(
            [
                make_release_candidate(
                    version=version,
                    released_time=release_date,
                    note=f"Official Apple AirPods firmware matrix listing for {model}.",
                    evidence_type="apple_airpods_matrix",
                    evidence_text=f"{model}: {version}",
                    source_url=url,
                    confidence=0.88 if release_date else 0.78,
                    rank=86,
                )
            ],
            source,
        )

    return []


def extract_published_date(html: str) -> str:
    published_patterns = [
        r"Published Date:\s*</span>\s*(?:&nbsp;|\s)*<time[^>]*>([^<]+)</time>",
        r"Published Date:\s*([^<\n]+)",
        r"<time[^>]+datetime=[\"']([^\"']+)[\"']",
    ]
    for pattern in published_patterns:
        match = re.search(pattern, html, re.I | re.S)
        if not match:
            continue
        parsed = parse_human_date_to_iso(html_to_text(match.group(1)))
        if parsed:
            return parsed
    return ""


def compare_cached_feeds(source: dict) -> str:
    kind = source.get("kind")
    if kind not in {"ios", "macos", "watchos"}:
        return ""
    catalogue = cached_response(LOOKUP_URL)
    rss = cached_response(RSS_URL)
    if catalogue is None or rss is None:
        return "Apple comparison unavailable: both feeds required"
    candidates = lookup_candidates(catalogue, source)
    assets = resolve_release_candidates(candidates, source)
    news = resolve_release_candidates(rss_candidates(rss, kind), source)
    if not assets or not news:
        return "Apple comparison unavailable: missing stable release"
    left, right = assets[0]["version"], news[0]["version"]
    label = "Corroborated" if compare_versions(left, right) == 0 else "Conflict"
    message = f"{label}: Apple catalogue {left}, developer RSS {right}"
    if label == "Corroborated":
        builds = {c["evidence"]["text"].split()[-1] for c in candidates
                  if c["version"] == left and re.search(r" [0-9]+[A-Z][0-9]+$", c["evidence"]["text"])}
        rss_build = news[0]["evidence"]["text"].split()[-1].strip("()")
        if builds and rss_build not in builds:
            message += f" (builds differ: catalogue {', '.join(sorted(builds))}, RSS {rss_build})"
    return message
