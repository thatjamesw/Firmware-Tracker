"""Run device attempts and verification within a shared network budget."""

import time
from typing import Any

from domain.health import utc_now
from domain.models import Release, ScanResult
from infrastructure.http import current_client
from scanning.fallback import configured_sources, select_source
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
        observed = []
        result = select_source(device_id, device_name, source, timeout, verbose, debug_devices, current, observed)
        if prior_health is not None and source:
            def probe(alternate):
                return select_source(device_id, device_name, alternate, timeout)
            check_sources(result, configured_sources(source), observed, current or [], prior_health, utc_now(), probe)
        elapsed = time.monotonic() - started
        fetch_elapsed = client.device_fetch_seconds()
    result["timing"] = {
        "total_seconds": round(elapsed, 3),
        "fetch_seconds": round(fetch_elapsed, 3),
        "parse_seconds": round(max(0, elapsed - fetch_elapsed), 3),
    }
    return result
