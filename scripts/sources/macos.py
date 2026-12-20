"""Official Mac application and ET-8550 downloads."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from .common import fetch_bytes, make_release_candidate, parse_html, resolve_release_candidates

VERSION = r"\d+(?:\.\d+){1,3}"


def candidate(source, version, date, evidence, note):
    return make_release_candidate(
        version=version, released_time=date, note=note, evidence_type=source["type"],
        evidence_text=evidence, source_url=source["url"], confidence=0.99,
    )


def sync_epson(source, timeout):
    page = parse_html(fetch_bytes(source["url"], timeout).decode())
    selected = page.select_one("#operating-system option[selected]")
    if not page.title or not selected or selected.get("value") != source["os"] or "ET-8550" not in page.title.get_text():
        return []
    component = source["kind"]
    pattern = r"OP\d{2}[A-Z]{2}" if component == "Firmware Updater" else VERSION
    releases = []
    for row in page.select(".support-resource"):
        title = row.select_one(".support-resource__title")
        if not title:
            continue
        label = title.get_text(strip=True)
        match = re.fullmatch(rf"{re.escape(component)} \(v({pattern})\)", label, re.I)
        fields = [el.get_text(strip=True) for el in row.select(".support-resource__attribute")]
        if match and len(fields) >= 4 and fields[3] == ".dmg":
            date = datetime.strptime(fields[1], "%d-%b-%Y").date().isoformat()
            releases.append(candidate(source, match[1], date, label, f"ET-8550 • {source['os']} (.dmg)"))
    return resolve_release_candidates(releases, source)


def sync_final_cut(source, timeout):
    results = json.loads(fetch_bytes(source["url"], timeout))["results"]
    return resolve_release_candidates([
        candidate(source, app["version"], app["currentVersionReleaseDate"][:10],
                  app["trackName"], app.get("releaseNotes", ""))
        for app in results if app["trackId"] == 424389933 and re.fullmatch(VERSION, app["version"])
    ], source)


def sync_resolve(source, timeout):
    releases = []
    for item in json.loads(fetch_bytes(source["url"], timeout))["downloads"]:
        if item.get("type") != "Product Release":
            continue
        for mac in (item.get("urls") or {}).get("Mac OS X", []):
            title = mac.get("downloadTitle", "")
            match = re.fullmatch(rf"DaVinci Resolve ({VERSION})", title)
            if match and mac.get("beta") == 255:
                date = datetime.fromtimestamp(item["numericDate"] / 1000, timezone.utc).date().isoformat()
                releases.append(candidate(source, match[1], date, title, item.get("desc", "")))
    return resolve_release_candidates(releases, source)


def sync_lightroom(source, timeout):
    page = parse_html(fetch_bytes(source["url"], timeout).decode())
    if not page.title or "Lightroom Classic" not in page.title.get_text():
        return []
    releases = []
    for heading in page.select("h2"):
        title = heading.get_text(" ", strip=True)
        match = re.fullmatch(rf"(\w+ \d{{4}}) release \(version ({VERSION})\)", title, re.I)
        if match:
            # Adobe supplies a release month and a separate page modification date.
            releases.append(candidate(source, match[2], "", title, f"{match[1]} release. See Adobe for details."))
    return resolve_release_candidates(releases, source)


def sync_calibrite(source, timeout):
    page = parse_html(fetch_bytes(source["url"], timeout).decode())
    releases = []
    for row in page.select(".dLoad"):
        calendar = row.select_one(".dlInfo .fa-calendar-alt")
        for link in row.select('.files a[href$=".dmg"]'):
            match = re.search(rf"/calibrite-PROFILER-({VERSION})\.dmg$", link["href"])
            if match and calendar:
                date = datetime.strptime(calendar.parent.get_text(strip=True), "%d/%m/%Y").date().isoformat()
                releases.append(candidate(source, match[1], date, link["href"], "Calibrite PROFILER for Mac."))
    return resolve_release_candidates(releases, source)
