"""Release contracts, version ordering, regression checks and history merging."""

import math
import re
import urllib.parse
from datetime import datetime, timezone
from typing import Any

def version_sort_key(version: str) -> tuple:
    clean = str(version or "").strip().lstrip("Vv")
    if not clean:
        return ()
    # Epson FWCJ21TL codes put the day before the year and month (OP16Q4 precedes OP04Q6).
    epson = re.fullmatch(r"OP(\d{2})([A-Z])([1-9ABC])", clean)
    if epson:
        return ((0, "op"), (0, epson[2].lower()), (1, int(epson[3], 16)), (1, int(epson[1])))
    parts = re.findall(r"\d+|[A-Za-z]+", clean)
    out = []
    for part in parts:
        if part.isdigit():
            out.append((1, int(part)))
        else:
            out.append((0, part.lower()))
    return tuple(out)


def compare_versions(left: str, right: str) -> int | None:
    left_key = version_sort_key(left)
    right_key = version_sort_key(right)
    if not left_key or not right_key:
        return None
    if left_key == right_key:
        return 0
    return 1 if left_key > right_key else -1


def get_latest_active_release(releases: list[dict[str, Any]]) -> dict[str, Any] | None:
    return max(
        (r for r in releases if isinstance(r, dict) and r.get("active") is True),
        key=lambda r: (version_sort_key(str(r.get("version") or "")), str(r.get("released_time") or "")),
        default=None,
    )


def make_release_candidate(
    *,
    version: str,
    released_time: str = "",
    note: str = "",
    evidence_type: str,
    evidence_text: str,
    source_url: str = "",
    confidence: float = 0.5,
    rank: int = 50,
) -> dict[str, Any]:
    return {
        "version": str(version or "").strip().lstrip("Vv"),
        "released_time": str(released_time or "").strip(),
        "release_note": {"en": str(note or "")},
        "arb": None,
        "active": True,
        "confidence": max(0.0, min(1.0, float(confidence))),
        "rank": int(rank),
        "evidence": {
            "type": str(evidence_type or "unknown"),
            "text": " ".join(str(evidence_text or "").split())[:500],
            "source_url": str(source_url or ""),
        },
    }


def _candidate_contract_errors(candidate: dict[str, Any], source: dict[str, Any] | None) -> list[str]:
    source = source if isinstance(source, dict) else {}
    errors: list[str] = []
    version = str(candidate.get("version") or "")
    released_time = str(candidate.get("released_time") or "")
    pattern = source.get("expected_version_pattern") or default_expected_version_pattern(source)
    if isinstance(pattern, str) and pattern:
        try:
            if not re.fullmatch(pattern, version):
                errors.append("version_pattern")
        except re.error:
            errors.append("invalid_expected_version_pattern")
    requires_date = source.get("requires_date", False)
    if released_time:
        try:
            datetime.fromisoformat(released_time)
        except ValueError:
            errors.append("invalid_date")
    if bool(requires_date) and not released_time:
        errors.append("missing_date")
    return errors


def default_expected_version_pattern(source: dict[str, Any]) -> str:
    source_type = str(source.get("type") or "")
    if source_type == "apple_support":
        kind = str(source.get("kind") or "")
        if kind == "airpods":
            return r"[0-9A-Za-z][0-9A-Za-z.\-]*"
        return r"\d+(?:\.\d+)*(?:[A-Za-z0-9.\-]*)?"
    if source_type == "tplink_downloads":
        return r"\d+(?:\.\d+)+(?: Build \d{8})?"
    if source_type == "playstation_support":
        return r"\d{2}\.\d{2}-\d{2}\.\d{2}\.\d{2}"
    if source_type in {"pihole_releases", "byd_release_notes"}:
        return r"\d+(?:\.\d+){1,2}"
    if source_type == "merlin_releases":
        return r"(?:\d+_)?\d+\.\d+_\d+"
    if source_type in {"dji_downloads", "atomos_support", "bambu_wiki", "godox_listing"}:
        return r"\d+(?:\.\d+)+"
    if source_type == "sony_cscs":
        return r"\d+(?:\.\d+)*"
    return ""


def resolve_release_candidates(
    candidates: list[dict[str, Any]],
    source: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    valid: list[dict[str, Any]] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        version = str(candidate.get("version") or "").strip()
        if not version:
            continue
        errors = _candidate_contract_errors(candidate, source)
        if errors:
            continue
        valid.append(candidate)

    if not valid:
        return []

    valid.sort(
        key=lambda item: (
            version_sort_key(str(item.get("version") or "")),
            float(item.get("confidence") or 0.0),
            int(item.get("rank") or 0),
            str(item.get("released_time") or ""),
        ),
        reverse=True,
    )
    return [normalize_release(valid[0])]


def normalize_release(raw: dict[str, Any]) -> dict[str, Any]:
    note = raw.get("release_note")
    if not isinstance(note, dict):
        note = {"en": ""}

    release = {
        "version": str(raw.get("version") or "").lstrip("Vv"),
        "released_time": str(raw.get("released_time") or ""),
        "release_note": {"en": str(note.get("en") or "")},
        "arb": raw.get("arb"),
        "active": bool(raw.get("active", False)),
    }
    if raw.get("date_precision") == "unknown":
        release["date_precision"] = "unknown"
    evidence = raw.get("evidence")
    if isinstance(evidence, dict):
        # Older TP-Link data kept the build only in the note, losing release identity.
        build = re.search(r"\bBuild: (\d{8})\b", release["release_note"]["en"])
        if evidence.get("type") == "tplink_download_item" and build and re.fullmatch(r"\d+(?:\.\d+)+", release["version"]):
            release["version"] += f" Build {build.group(1)}"
        release["evidence"] = {
            "type": str(evidence.get("type") or ""),
            "text": str(evidence.get("text") or ""),
            "source_url": str(evidence.get("source_url") or ""),
        }
    if "confidence" in raw:
        release["confidence"] = max(0.0, min(1.0, float(raw.get("confidence") or 0.0)))
    return release


def validate_releases(releases: Any, source: dict[str, Any]) -> None:
    """Check adapter output before normalization can hide malformed fields."""
    if not isinstance(releases, list):
        raise ValueError("Parser contract: expected a list of releases")
    for release in releases:
        if not isinstance(release, dict):
            raise ValueError("Parser contract: expected a release object")
        note = release.get("release_note")
        if (
            not isinstance(release.get("version"), str) or not release["version"].strip()
            or not isinstance(release.get("released_time"), str)
            or type(release.get("active")) is not bool
            or not isinstance(note, dict) or not isinstance(note.get("en"), str)
        ):
            raise ValueError("Parser contract: invalid version, date, active flag or English release note")
        errors = _candidate_contract_errors(release, source)
        if errors:
            raise ValueError(f"Parser contract: {', '.join(errors)}")
        if "evidence" in release:
            evidence = release["evidence"]
            if not isinstance(evidence, dict) or any(not isinstance(evidence.get(key), str) for key in ("type", "text", "source_url")):
                raise ValueError("Parser contract: invalid evidence")
            url = urllib.parse.urlparse(evidence["source_url"])
            if url.scheme not in {"http", "https"} or not url.hostname:
                raise ValueError("Parser contract: evidence must reference an HTTP(S) URL")
        if "confidence" in release:
            confidence = release["confidence"]
            if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
                raise ValueError("Parser contract: confidence must be between 0 and 1")


def normalize_releases(releases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized = [normalize_release(r) for r in releases if isinstance(r, dict)]

    def sort_key(item: dict[str, Any]) -> tuple[int, str]:
        date_text = str(item.get("released_time") or "")
        try:
            dt = datetime.fromisoformat(date_text)
            ts = int(dt.replace(tzinfo=timezone.utc).timestamp())
        except ValueError:
            ts = -1
        return (ts, str(item.get("version") or ""))

    normalized.sort(key=sort_key, reverse=True)
    return normalized


def parse_iso_date(date_text: str) -> datetime | None:
    clean = date_text.strip()
    if clean.endswith("Z"):
        clean = f"{clean[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(clean)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def should_accept_release_update(
    current_releases: list[dict[str, Any]],
    new_releases: list[dict[str, Any]],
    source: dict[str, Any] | None,
) -> tuple[bool, str]:
    if not current_releases:
        return True, ""
    if not new_releases:
        return False, "guardrail: new parser output has no releases"
    if isinstance(source, dict) and bool(source.get("allow_regression")):
        return True, ""

    current_latest = get_latest_active_release(current_releases)
    new_latest = get_latest_active_release(new_releases)
    if not current_latest or not new_latest:
        return True, ""

    current_version = str(current_latest.get("version") or "").strip()
    new_version = str(new_latest.get("version") or "").strip()
    current_date = parse_iso_date(str(current_latest.get("released_time") or ""))
    new_date = parse_iso_date(str(new_latest.get("released_time") or ""))
    version_cmp = compare_versions(new_version, current_version)
    if current_version and new_version and version_cmp is not None and version_cmp > 0:
        return True, ""
    if current_version and new_version and version_cmp is not None and version_cmp < 0:
        detail = " and older latest release date" if current_date and new_date and new_date <= current_date else ""
        return (
            False,
            f"guardrail: parser returned an older latest version{detail} than current stored data",
        )

    if (source and source.get("type") == "apple_support"
            and current_version and current_version == new_version and current_date):
        # AirPods articles can move dates. HomePod fallbacks omit them.
        kind = source.get("kind")
        if not new_date and kind not in {"airpods", "homepod"}:
            return False, "guardrail: apple latest version unchanged but release date is now missing"
        if new_date and new_date > current_date and kind != "airpods":
            return False, "guardrail: apple latest version unchanged but release date moved later"
    if current_date and new_date and new_date < current_date:
        return (
            False,
            "guardrail: parser returned an older latest release date than current stored data",
        )
    return True, ""


def release_identity(release: dict[str, Any]) -> str:
    return str(release.get("version") or "").strip().lower()


def merge_release_metadata(
    current_releases: list[dict[str, Any]],
    new_releases: list[dict[str, Any]],
    source: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Keep incoming release identity while preserving older metadata the parser can no longer see."""
    is_airpods_article_source = (
        isinstance(source, dict)
        and str(source.get("type") or "") == "apple_support"
        and str(source.get("kind") or "") == "airpods"
    )
    current_releases = normalize_releases(current_releases)
    new_releases = normalize_releases(new_releases)
    incoming_latest = get_latest_active_release(new_releases)
    current_by_version = {
        release_identity(rel): rel
        for rel in current_releases
        if isinstance(rel, dict) and release_identity(rel)
    }
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()

    for rel in new_releases:
        key = release_identity(rel)
        if not key:
            continue
        prior = current_by_version.get(key, {})
        item = dict(rel)
        if prior:
            if (
                is_airpods_article_source
                and item.get("released_time")
                and prior.get("released_time")
            ):
                item["released_time"] = prior["released_time"]
            elif not item.get("released_time") and prior.get("released_time") and item.get("date_precision") != "unknown":
                item["released_time"] = prior["released_time"]
            note = item.get("release_note")
            prior_note = prior.get("release_note")
            if (
                isinstance(prior_note, dict)
                and isinstance(note, dict)
                and not str(note.get("en") or "").strip()
                and str(prior_note.get("en") or "").strip()
            ):
                item["release_note"] = prior_note
        merged.append(item)
        seen.add(key)

    for rel in current_releases:
        key = release_identity(rel)
        if key and key not in seen:
            preserved = dict(rel)
            preserved["active"] = bool(preserved.get("active", True))
            if (
                source and source.get("allow_regression") and incoming_latest
                and compare_versions(preserved["version"], incoming_latest["version"]) == 1
            ):
                preserved["active"] = False
            merged.append(preserved)
            seen.add(key)

    return normalize_releases(merged)


def prepare_release_update(
    current: list[dict[str, Any]], incoming: list[dict[str, Any]],
    source: dict[str, Any] | None, status: str = "ok",
) -> tuple[bool, str, list[dict[str, Any]]]:
    """Validate raw parser output before history can conceal a regression."""
    if status == "ok_empty":
        return True, "", current
    original = current
    current = normalize_releases(current)
    incoming = normalize_releases(incoming)
    accepted, reason = should_accept_release_update(current, incoming, source)
    return accepted, reason, merge_release_metadata(current, incoming, source) if accepted else original
