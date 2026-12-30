"""Render the same scan for the console and GitHub Actions."""

import html
import json

from domain.health import HEALTHY
from domain.models import ScanPlan


def console_report(plan: ScanPlan, metrics: dict) -> str:
    lines = [f"Discovery [{key}]: " + "; ".join(messages)
             for key, messages in metrics["discovery"].items()]
    lines.append("Updated devices: " + ", ".join(plan.updates) if plan.updates
                 else "No firmware updates found from configured official sources.")
    if plan.metadata:
        lines.append("History or metadata only: " + ", ".join(plan.metadata))
    skipped = [r for r in plan.results if r["status"] not in HEALTHY]
    if skipped:
        lines.append("Skipped devices:")
        lines.extend(f"- {r['device_id']} ({r['reason']})" for r in skipped)
    counts = plan.status["health_counts"]
    lines.append("Source health summary: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    for group, title in (
        ("issues", "Source issues detected (app will continue using last known good data):"),
        ("transient_issues", "Transient source fetch issues detected (not surfaced as persistent UI source issues):"),
    ):
        if plan.status[group]:
            lines.append(title)
            lines.extend(f"- {i['vendor']}: {i['device_id']} ({i['status']}: {i['reason']})"
                         for i in plan.status[group])
    lines.append("Scan metrics: " + json.dumps({"elapsed_seconds": metrics["elapsed_seconds"], **metrics["fetch"]}))
    return "\n".join(lines)


def format_scan_summary(sync_status: dict, updated_devices: list[str], metrics: dict, device_names: dict) -> str:
    counts = sync_status["health_counts"]
    fetch = metrics["fetch"]
    lines = [
        f"Updated devices: {len(updated_devices)}",
        f"Elapsed: {metrics['elapsed_seconds']} seconds; requests: {fetch['requests']}; retries: {fetch['retries']}",
        "Source health: " + ", ".join(f"{key}={value}" for key, value in counts.items()),
        "",
    ]
    if metrics.get("discovery"):
        lines.append("Discovery (advisory)")
        for device_id, messages in metrics["discovery"].items():
            lines.append(f"{device_names.get(device_id, device_id)}: " + "; ".join(messages))
        lines.append("")
    for device_id, health in sync_status["device_health"].items():
        label = health["status"].replace("_", " ")
        if device_id in updated_devices:
            label += "; firmware data updated"
        if health.get("manual_verified_utc"):
            label += f"; manually verified {health['manual_verified_utc']}"
        if health.get("last_error_reason"):
            label += f"; {health['last_error_reason']}"
        lines.append(f"{device_names.get(device_id, device_id)}: {label}")
    return "## Firmware scan\n\n<pre>" + html.escape("\n".join(lines)) + "</pre>\n"
