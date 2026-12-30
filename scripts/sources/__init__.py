"""Source parser registry for firmware sync."""

from collections.abc import Callable
from dataclasses import dataclass

from models import Release
from .apple import sync_apple_support
from .atomos import sync_atomos_support
from .bambu import sync_bambu_wiki
from .byd import sync_byd_release_notes
from .dji import sync_dji_downloads
from .godox import sync_godox_listing
from . import macos
from .merlin import sync_merlin_releases
from .pihole import sync_pihole_releases
from .playstation import sync_playstation_support
from .sony import sync_sony_cscs
from .static_source import sync_static
from .tplink import sync_tplink_downloads


@dataclass(frozen=True)
class Adapter:
    vendor: str
    fetch: Callable[[str, dict, int], list[Release]]
    check_staleness: bool = False
    enrich_date: bool = False


def by_source(handler):
    """Adapt parsers that use only the configured source and timeout."""
    def fetch(name, source, timeout):
        return handler(source, timeout)
    return fetch


ADAPTERS = {
    "dji_downloads": Adapter("dji", sync_dji_downloads),
    "sony_cscs": Adapter("sony", by_source(sync_sony_cscs), check_staleness=True, enrich_date=True),
    "godox_listing": Adapter("godox", by_source(sync_godox_listing)),
    "apple_support": Adapter("apple", by_source(sync_apple_support), check_staleness=True),
    "atomos_support": Adapter("atomos", by_source(sync_atomos_support)),
    "bambu_wiki": Adapter("bambu", by_source(sync_bambu_wiki)),
    "tplink_downloads": Adapter("tplink", by_source(sync_tplink_downloads)),
    "playstation_support": Adapter("playstation", by_source(sync_playstation_support)),
    "pihole_releases": Adapter("pihole", by_source(sync_pihole_releases)),
    "byd_release_notes": Adapter("byd", by_source(sync_byd_release_notes)),
    "merlin_releases": Adapter("asuswrt-merlin", by_source(sync_merlin_releases)),
    "epson_downloads": Adapter("epson", by_source(macos.sync_epson), check_staleness=True),
    "epson_japan_firmware": Adapter("epson", by_source(macos.sync_epson_japan), check_staleness=True),
    "final_cut_downloads": Adapter("apple", by_source(macos.sync_final_cut), check_staleness=True),
    "resolve_downloads": Adapter("blackmagic", by_source(macos.sync_resolve)),
    "lightroom_downloads": Adapter("adobe", by_source(macos.sync_lightroom)),
    "calibrite_downloads": Adapter("calibrite", by_source(macos.sync_calibrite)),
    "static": Adapter("static", by_source(sync_static)),
}
