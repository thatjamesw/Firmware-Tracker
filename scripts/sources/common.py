"""Text and date parsing helpers shared by source adapters."""

import json
import os
import re
import tempfile
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup


def write_json_atomic(path: Path, payload: Any) -> None:
    """Replace data only after the complete JSON has been written successfully."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(payload, out, indent=2, ensure_ascii=True)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def parse_html(value: str) -> BeautifulSoup:
    return BeautifulSoup(value, "html.parser")


def normalize_space(text: str) -> str:
    return " ".join(text.split())


def html_to_text(value: str) -> str:
    no_tags = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", value, flags=re.I | re.S)
    no_tags = re.sub(r"<[^>]+>", " ", no_tags)
    return normalize_space(unescape(no_tags))


def extract_attr(tag_html: str, attr_name: str) -> str:
    pattern = rf"""\b{re.escape(attr_name)}\s*=\s*(["'])(.*?)\1"""
    match = re.search(pattern, tag_html, re.I | re.S)
    return unescape(match.group(2)).strip() if match else ""


def as_iso_date(date_text: str) -> str:
    clean = date_text.strip().replace(".", "-").replace("/", "-")
    match = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", clean)
    if not match:
        return ""
    year, month, day = match.groups()
    try:
        return datetime(int(year), int(month), int(day)).date().isoformat()
    except ValueError:
        return ""


def parse_human_date_to_iso(date_text: str) -> str:
    clean = normalize_space(date_text).replace(",", "")
    for fmt in (
        "%d %b %Y",
        "%d %B %Y",
        "%B %d %Y",
        "%b %d %Y",
        "%Y-%m-%d",
        "%Y.%m.%d",
        "%Y/%m/%d",
        "%m/%d/%Y",
        "%d/%m/%Y",
    ):
        try:
            return datetime.strptime(clean, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return as_iso_date(clean)


def download_paths(html: str):
    for match in re.finditer(r'''\bhref\s*=\s*["']([^"']{1,2048})["']''', html, re.I):
        path = unquote(urlsplit(match[1]).path)
        if path.lower().endswith((".zip", ".rar", ".bin", ".exe")):
            yield path


def filename_versions(paths: set[str]) -> set[str]:
    versions = set()
    for path in paths:
        if path.startswith("heading:"):
            continue
        match = re.search(r"(?<![a-z0-9])v(\d{1,5}(?:\.\d{1,5}){1,3})(?![\d.]*\d)", path.rsplit("/", 1)[-1], re.I)
        if match:
            versions.add(match[1])
    return versions
