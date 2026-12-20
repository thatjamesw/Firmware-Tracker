"""Advisory checks over completed downloads. Never select or publish a release here."""

import hashlib
import re
from datetime import datetime
from urllib.parse import unquote, urlsplit

from sources import apple, dji, tplink
from network import cached_response
from releases import compare_versions, get_latest_active_release, resolve_release_candidates, version_sort_key
from sources.common import html_to_text


def manual_review(verified: str | None, now: str) -> str:
    try:
        stamp = datetime.fromisoformat(verified)
        age = (datetime.fromisoformat(now) - stamp).days
    except (TypeError, ValueError):
        return "Review required: missing or invalid manual verification date"
    if age < 0:
        return "Review required: manual verification date is in the future"
    if age >= 90:
        label = "Attention required"
    elif age >= 60:
        label = "Review overdue"
    elif age >= 30:
        label = "Review recommended"
    else:
        label = "Recently verified"
    return f"{label}: last manual check {age} days ago"


def apple_comparison(source: dict) -> str:
    kind = source.get("kind")
    if kind not in {"ios", "macos", "watchos"}:
        return ""
    catalogue = cached_response(apple.LOOKUP_URL)
    rss = cached_response(apple.RSS_URL)
    if catalogue is None or rss is None:
        return "Apple comparison unavailable: both feeds required"
    assets = resolve_release_candidates(apple.lookup_candidates(catalogue, source), source)
    news = resolve_release_candidates(apple.rss_candidates(rss, kind), source)
    if not assets or not news:
        return "Apple comparison unavailable: missing stable release"
    left, right = assets[0]["version"], news[0]["version"]
    label = "Corroborated" if compare_versions(left, right) == 0 else "Conflict"
    return f"{label}: Apple catalogue {left}, developer RSS {right}"


def download_paths(html: str):
    for match in re.finditer(r'''\bhref\s*=\s*["']([^"']{1,2048})["']''', html, re.I):
        path = unquote(urlsplit(match[1]).path)
        if path.lower().endswith((".zip", ".rar", ".bin", ".exe")):
            yield path


def godox_evidence(source: dict, latest: dict | None):
    # A model-specific file can survive a redesign that breaks the listing parser.
    model = source["title_contains"].lower().split(" firmware")[0].strip()
    if not model:
        return
    heading = re.compile(rf"(?<![a-z0-9]){re.escape(model)}\s+firmware\s+v?\s*(\d+(?:\.\d+)+)", re.I)
    base = source["url"].rstrip("/")
    for page in range(1, int(source.get("page_count", 1)) + 1):
        url = f"{base}_{page}/" if page > 1 else f"{base}/"
        data = cached_response(url)
        if data is None:
            break
        html = data.decode(errors="replace")
        for version in heading.findall(html_to_text(html)):
            yield f"heading:{version}"
        for path in download_paths(html):
            if re.search(rf"(?<![a-z0-9]){re.escape(model)}(?![a-z0-9])", path.rsplit("/", 1)[-1], re.I):
                yield path
        if latest and latest.get("evidence", {}).get("source_url") == url:
            break
    # Some older downloads are named with a numeric ID only.
    if latest:
        note = latest.get("release_note", {}).get("en", "")
        if ". Download: " in note:
            yield unquote(urlsplit(note.rsplit(". Download: ", 1)[1]).path)


def tplink_evidence(source: dict):
    model, hw = source.get("model"), source.get("hardware_version")
    if not model or not hw:
        return set(), set()
    data = cached_response(tplink.resolve_hardware_version_url(source["url"], hw))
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
    return paths, versions


def firmware_evidence(source: dict, name: str, latest: dict | None):
    """Return model-specific fingerprint inputs and explicit versions from download names."""
    kind = source["type"]
    if kind == "godox_listing":
        paths = set(godox_evidence(source, latest))
    elif kind == "dji_downloads":
        data = cached_response(source["url"])
        if not data:
            return set(), set()
        items = dji.parse_dji_release_note_items(data.decode(errors="replace"))
        links = dji.pick_dji_release_notes_pdfs(items, source.get("model") or name)
        paths = {unquote(urlsplit(link).path) for link in links}
    elif kind == "tplink_downloads":
        return tplink_evidence(source)
    else:
        return set(), set()
    versions = set()
    for path in paths:
        if path.startswith("heading:"):
            continue
        match = re.search(r"(?<![a-z0-9])v(\d{1,5}(?:\.\d{1,5}){1,3})(?![\d.]*\d)", path.rsplit("/", 1)[-1], re.I)
        if match:
            versions.add(match[1])
    return paths, versions


def review_downloads(result: dict, name: str, health: dict, previous: dict | None, messages: list[str]):
    source = result["used_source"]
    latest = get_latest_active_release(result["releases"])
    paths, versions = firmware_evidence(source, name, latest)
    version = latest["version"] if latest else ""
    if versions:
        candidate = max(versions, key=version_sort_key)
        if not latest:
            messages.append(f"Review: download suggests {candidate} but no release parsed")
        elif compare_versions(candidate, version) != 0 and not (
            source["type"] == "tplink_downloads" and version.startswith(candidate)
        ):
            messages.append(f"Conflict: download {candidate}, parsed {version}")
    if not paths:
        if previous and result["status"] in {"ok", "no_entries", "ok_empty"}:
            messages.append("Review: previously observed firmware evidence missing")
        return
    digest = hashlib.sha256("\n".join(sorted(paths)).encode()).hexdigest()
    if previous and previous["digest"] != digest and (not version or previous["version"] == version):
        messages.append("Review: firmware evidence changed without a new parsed version")
    if latest and result["status"] == "ok":
        health["firmware_fingerprint"] = {"digest": digest, "version": version}


def review_scan(results: list[dict], status: dict, prior: dict, names: dict) -> dict:
    findings = {}
    for result in results:
        key = result["device_id"]
        health = status["device_health"][key]
        source = result.get("used_source") or {}
        messages = []
        previous = prior.get("device_health", {}).get(key, {}).get("firmware_fingerprint")
        if previous:
            health["firmware_fingerprint"] = previous
        if result.get("used_fallback") and result["status"] in {"ok", "ok_empty"}:
            attempts = result.get("previous_attempts", [])
            if attempts and attempts[0]["status"] == "ok":
                messages.append("Secondary source used for release details")
            else:
                messages.append(f"Fallback {result['used_source_index']} used ({source.get('type')})")
            for index, attempt in enumerate(attempts):
                label = "primary" if not index else f"fallback {index}"
                messages.append(f"{label} {attempt['status']}: {attempt['reason']}".rstrip(": "))
        if health["status"] == "manual_fallback" or source.get("manual_verified_utc"):
            messages.append(manual_review(source.get("manual_verified_utc"), status["last_run_utc"]))

        try:
            if source.get("type") == "apple_support":
                comparison = apple_comparison(source)
                if comparison:
                    messages.append(comparison)
            elif source.get("type") in {"godox_listing", "dji_downloads", "tplink_downloads"}:
                review_downloads(result, names[key], health, previous, messages)
        except Exception as exc:
            # Optional evidence must never prevent other devices from publishing.
            messages.append(f"Comparison unavailable ({type(exc).__name__})")
        if messages:
            findings[key] = messages
    return findings
