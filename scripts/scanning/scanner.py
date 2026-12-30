"""Run device attempts and verification within a shared network budget."""

import time
from typing import Any

from domain.health import utc_now
from domain.models import Release, ScanResult, fallback_sources
from infrastructure.http import current_client
from scanning.fallback import select_source, try_source
from scanning.verification import check_sources


def process_device(
    device_id: str,
    device_name: str,
    source: dict[str, Any] | None,
    timeout: int,
    verbose: bool = False,
    debug_devices: set[str] | frozenset[str] | None = None,
    budget: float = 120,
    current: list[Release] | None = None,
    prior_health: dict | None = None,
) -> ScanResult:
    started = time.monotonic()
    client = current_client()
    with client.fetch_budget(budget):
        current = current or []
        sources = [source, *fallback_sources(source)] if isinstance(source, dict) else []
        debug = verbose or device_id in (debug_devices or ())
        result, observed = select_source(device_id, device_name, sources, timeout, current, debug)
        if prior_health is not None and sources:
            def probe(alternate):
                return try_source(device_id, device_name, alternate, timeout)
            check_sources(result, sources, observed, current, prior_health, utc_now(), probe)
        elapsed = time.monotonic() - started
        fetch_elapsed = client.device_fetch_seconds()
    result["timing"] = {
        "total_seconds": round(elapsed, 3),
        "fetch_seconds": round(fetch_elapsed, 3),
        "parse_seconds": round(max(0, elapsed - fetch_elapsed), 3),
    }
    return result
