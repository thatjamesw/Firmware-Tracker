"""Source parser registry for firmware sync."""

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlparse

from domain.models import Release
from .apple import AIRPODS_URL, sync_apple_support
from .atomos import sync_atomos_support
from .bambu import sync_bambu_wiki
from .byd import sync_byd_release_notes
from .dji import sync_dji_downloads
from .godox import sync_godox_listing
from . import macos
from .merlin import RELEASE_FEED_URL as MERLIN_RELEASE_FEED_URL, sync_merlin_releases
from .pihole import RELEASES_URL as PIHOLE_RELEASES_URL, sync_pihole_releases
from .playstation import sync_playstation_support
from .sony import sync_sony_cscs
from .static_source import sync_static
from .tplink import sync_tplink_downloads


@dataclass(frozen=True)
class Adapter:
    vendor: str
    fetch: Callable[[str, dict, int], list[Release]]
    category: str
    domains: tuple[str, ...]
    required: tuple[str, ...] = ()
    check_staleness: bool = False
    enrich_date: bool = False

    def domain_match(self, host: str) -> int:
        """Prefer a specific vendor subdomain over a broader parent domain."""
        return max((len(d) for d in self.domains if host == d or host.endswith("." + d)), default=0)


def by_source(handler):
    """Adapt parsers that use only the configured source and timeout."""
    def fetch(name, source, timeout):
        return handler(source, timeout)
    return fetch


ADAPTERS = {
    "dji_downloads": Adapter(
        "dji", sync_dji_downloads, "Cameras",
        ("dji.com",),
    ),
    "sony_cscs": Adapter(
        "sony", by_source(sync_sony_cscs), "Cameras",
        ("sony.com", "sony.co.uk", "sony.co.jp", "alphauniverse.com"), required=("mdl",), check_staleness=True, enrich_date=True,
    ),
    "godox_listing": Adapter(
        "godox", by_source(sync_godox_listing), "Lighting",
        ("godox.com",), required=("title_contains",),
    ),
    "apple_support": Adapter(
        "apple", by_source(sync_apple_support), "Apple",
        ("apple.com",), required=("kind",), check_staleness=True,
    ),
    "atomos_support": Adapter(
        "atomos", by_source(sync_atomos_support), "Cameras",
        ("atomos.com",),
    ),
    "bambu_wiki": Adapter(
        "bambu", by_source(sync_bambu_wiki), "3D Printer",
        ("bambulab.com",), required=("series",),
    ),
    "tplink_downloads": Adapter(
        "tplink", by_source(sync_tplink_downloads), "Networking",
        ("tp-link.com",), required=("model", "hardware_version"),
    ),
    "playstation_support": Adapter(
        "playstation", by_source(sync_playstation_support), "Gaming",
        ("playstation.com",),
    ),
    "pihole_releases": Adapter(
        "pihole", by_source(sync_pihole_releases), "Networking",
        ("github.com",),
    ),
    "byd_release_notes": Adapter(
        "byd", by_source(sync_byd_release_notes), "Vehicles",
        ("byd.no", "bydauto.dk"),
    ),
    "merlin_releases": Adapter(
        "asuswrt-merlin", by_source(sync_merlin_releases), "Networking",
        ("sourceforge.net",),
    ),
    "epson_downloads": Adapter(
        "epson", by_source(macos.sync_epson), "Printing",
        ("epson.eu", "epson.co.uk"), required=("kind", "os"), check_staleness=True,
    ),
    "epson_japan_firmware": Adapter(
        "epson", by_source(macos.sync_epson_japan), "Printing",
        ("epson.jp",), check_staleness=True,
    ),
    "final_cut_downloads": Adapter(
        "apple", by_source(macos.sync_final_cut), "Creative software",
        ("itunes.apple.com",), check_staleness=True,
    ),
    "resolve_downloads": Adapter(
        "blackmagic", by_source(macos.sync_resolve), "Creative software",
        ("blackmagicdesign.com",),
    ),
    "lightroom_downloads": Adapter(
        "adobe", by_source(macos.sync_lightroom), "Creative software",
        ("helpx.adobe.com",),
    ),
    "calibrite_downloads": Adapter(
        "calibrite", by_source(macos.sync_calibrite), "Creative software",
        ("calibrite.com",),
    ),
    "static": Adapter(
        "static", by_source(sync_static), "Cameras",
        (),
    ),
}


def infer_type(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    matches = []
    for kind, adapter in ADAPTERS.items():
        score = adapter.domain_match(host)
        if not score:
            continue
        if kind == "pihole_releases" and not PIHOLE_RELEASES_URL.fullmatch(url):
            continue
        if kind == "merlin_releases" and not MERLIN_RELEASE_FEED_URL.fullmatch(url):
            continue
        matches.append((score, kind))
    if not matches:
        raise ValueError("This vendor is not supported automatically. Choose static for a manual entry.")
    return max(matches)[1]


def validate_source(source: dict) -> None:
    kind = source.get("type")
    if kind not in ADAPTERS:
        raise ValueError("Unknown source type")
    url = source.get("url") or source.get("page_url", "")
    if not url and ((kind == "sony_cscs" and source.get("mdl")) or (kind == "static" and source.get("release"))):
        return
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Use an official HTTPS support/download page without credentials")
    if kind != "static" and not (kind == "apple_support" and url == AIRPODS_URL and source.get("kind") == "airpods"):
        host = parsed.hostname.lower()
        if not ADAPTERS[kind].domain_match(host):
            raise ValueError(f"Use an official {ADAPTERS[kind].vendor} domain for this source")
    if kind == "pihole_releases" and not PIHOLE_RELEASES_URL.fullmatch(url):
        raise ValueError("Use the official GitHub releases page for Pi-hole Core, Web or FTL")
    if kind == "merlin_releases" and not MERLIN_RELEASE_FEED_URL.fullmatch(url):
        raise ValueError("Use the Asuswrt-Merlin RSS feed for the exact model's Release folder")
    for field in ADAPTERS[kind].required:
        if not source.get(field):
            raise ValueError(f"{kind} needs {field}; fill in the model or variant field")
    if kind == "atomos_support" and not (source.get("model") or source.get("article_id")):
        raise ValueError("atomos_support needs model; use the exact product heading, for example Ninja V")
    if kind == "apple_support":
        if source["kind"] not in {"ios", "macos", "watchos", "airpods", "homepod"}:
            raise ValueError("Apple variant must be ios, macos, watchos, airpods, or homepod")
        if source["kind"] == "airpods" and not source.get("model"):
            raise ValueError("AirPods needs the exact model name from Apple's firmware matrix")
