"""Official Mac application and ET-8550 downloads."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from .common import ListingAbsent, parse_html
from infrastructure.http import fetch_bytes
from domain.releases import make_release_candidate, resolve_release_candidates
from infrastructure.http import parse_once

VERSION = r"\d+(?:\.\d+){1,3}"


def candidate(source, version, date, evidence, note):
    return make_release_candidate(
        version=version, released_time=date, note=note, evidence_type=source["type"],
        evidence_text=evidence, source_url=source["url"], confidence=0.99,
    )


EPSON_BUILD = r"OP\d{2}[A-Z][1-9ABC]"


def sync_epson_japan(source, timeout):
    """Use only the shared Mac package, never a generic Japanese model version."""
    if source["url"] != "https://www.epson.jp/support/portal/download/ew-m973a3t.htm":
        raise ValueError("Expected the Epson Japan EW-M973A3T catalogue")
    page = parse_html(fetch_bytes(source["url"], timeout).decode())
    section = page.select_one('[id^="ファームウェア_macOS_"]')
    if not section:
        return []
    box = section.find_next_sibling("div")
    if not box or not box.select_one(".cmn-download-box__title"):
        return []
    title = "最新ファームウェア・アップデーター"
    if box.select_one(".cmn-download-box__title").get_text(strip=True) != title:
        return []
    link = box.select_one("a[href]")
    if not link or not re.fullmatch(r"/dl_soft/readme/\d+\.htm", link["href"]):
        return []
    url = "https://www.epson.jp" + link["href"]
    detail = parse_html(fetch_bytes(url, timeout).decode())
    fields = {dt.get_text(strip=True): dd.get_text(strip=True)
              for dt in detail.select("dl > dt") if (dd := dt.find_next_sibling("dd"))}
    version = fields.get("Ver/Rev", "")
    filename = f"FWCJ21TL_{version}.dmg"
    if (fields.get("製品型番") != "EW-M973A3T" or fields.get("ソフトウェア名称") != title
            or not re.fullmatch(EPSON_BUILD, version)
            or not detail.select_one(f'a[href$="/{filename}"]')
            or f"バージョン：{version}" not in box.stripped_strings):
        return []
    date = datetime.strptime(fields["公開日"], "%Y年%m月%d日").date().isoformat()
    return resolve_release_candidates([make_release_candidate(
        version=version, released_time=date, evidence_type=source["type"],
        evidence_text=filename, source_url=url, confidence=0.9,
        note="Epson Japan lists this shared firmware package for the EW-M973A3T. "
             "The date is for Japan. Confirm ET-8550 availability on your printer or in Epson Software Updater.",
    )], source)


def epson_catalogue(data: bytes):
    return parse_html(data.decode())


def sync_epson(source, timeout):
    page = parse_once(epson_catalogue, fetch_bytes(source["url"], timeout))
    selected = page.select_one("#operating-system option[selected]")
    if not page.title or not selected or selected.get("value") != source["os"] or "ET-8550" not in page.title.get_text():
        raise ValueError("Epson page does not match ET-8550 and requested operating system")
    component = source["kind"]
    pattern = EPSON_BUILD if component == "Firmware Updater" else VERSION
    releases = []
    labels = []
    for row in page.select(".support-resource"):
        title = row.select_one(".support-resource__title")
        if not title:
            continue
        label = title.get_text(strip=True)
        labels.append(label)
        match = re.fullmatch(rf"{re.escape(component)} \(v({pattern})\)", label, re.I)
        fields = [el.get_text(strip=True) for el in row.select(".support-resource__attribute")]
        if match and len(fields) >= 4 and fields[3] == ".dmg":
            date = datetime.strptime(fields[1], "%d-%b-%Y").date().isoformat()
            releases.append(candidate(source, match[1], date, label, f"ET-8550 • {source['os']} (.dmg)"))
    if not releases and component == "Firmware Updater":
        known = any(label.startswith(("Driver (v", "EPSON Scan 2 (v", "Epson Software updater (v")) for label in labels)
        if not known or any(label.lower().startswith("firmware updater") for label in labels):
            raise ValueError("Unrecognised Epson firmware listing or catalogue layout")
        raise ListingAbsent("Epson EU catalogue has no Firmware Updater for the selected OS")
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
        info = row.select_one(".dlInfo")
        if not info:
            continue
        # Keep the date paired with its installer, independent of decorative icons.
        date_match = re.search(r"\b\d{1,2}/\d{1,2}/\d{4}\b", info.get_text(" ", strip=True))
        if not date_match:
            continue
        for link in row.select("a[href]"):
            href = link["href"]
            match = re.search(rf"/calibrite-PROFILER-({VERSION})\.dmg$", urlsplit(href).path)
            if match:
                date = datetime.strptime(date_match[0], "%d/%m/%Y").date().isoformat()
                releases.append(candidate(source, match[1], date, href, "Calibrite PROFILER for Mac."))
    return resolve_release_candidates(releases, source)
