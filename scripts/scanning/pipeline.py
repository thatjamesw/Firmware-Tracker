"""Collect per-device observations and prepare a proposed tracker update."""

from dataclasses import dataclass
from time import monotonic

from domain.decisions import plan_updates
from domain.health import utc_now
from domain.models import ScanPlan, ScanResult, list_tracked_devices
from infrastructure.http import ScanClient
from scanning.discovery import review_scan
from scanning.scanner import process_device


@dataclass(frozen=True)
class ScanOptions:
    timeout: int = 30
    device_budget: float = 120
    max_workers: int = 8
    verbose: bool = False
    debug_devices: frozenset[str] = frozenset()


def collect(payload: dict, names: dict[str, str], client: ScanClient, options: ScanOptions) -> list[ScanResult]:
    sources = payload["sources"]
    prior = sources.get("sync_status", {}).get("device_health", {})

    def check(key):
        return process_device(
            key, names[key], sources["device_sources"][key], options.timeout,
            verbose=options.verbose, debug_devices=options.debug_devices,
            budget=options.device_budget, current=payload["firmware_index"].get(key, {}).get("releases", []),
            prior_health=prior.get(key, {}),
        )

    with client.worker_pool(options.max_workers) as pool:
        return list(pool.map(check, sorted(names)))


def run_scan(payload: dict, client: ScanClient, options: ScanOptions) -> tuple[ScanPlan, dict]:
    """Run the scan and advisory checks without publishing the proposed data."""
    started = monotonic()
    names = list_tracked_devices(payload)
    results = collect(payload, names, client, options)
    plan = plan_updates(payload, results, now=utc_now())
    review_started = monotonic()
    with client.bound():
        discovery = review_scan(plan.results, plan.status, payload["sources"].get("sync_status", {}), names)
    finished = monotonic()
    metrics = {
        "elapsed_seconds": round(finished - started, 3),
        "fetch": client.fetch_metrics(),
        "discovery": discovery,
        "metadata_changes": plan.metadata,
        "discovery_seconds": round(finished - review_started, 3),
        "devices": {r["device_id"]: r.get("timing", {}) for r in results},
    }
    return plan, metrics
