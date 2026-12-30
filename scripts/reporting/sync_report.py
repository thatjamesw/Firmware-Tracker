"""Summarize an automated sync against the checkout before the scan."""

import html

from domain.health import HEALTHY
from domain.releases import get_latest_active_release
from domain.models import list_tracked_devices


def literal(value):
    text = " ".join(str(value).split())[:300]
    return "<code>" + html.escape(text).replace("|", "&#124;").replace("@", "&#64;") + "</code>"


def render_report(before, after, discovery):
    names = list_tracked_devices(after)
    status = after["sources"]["sync_status"]
    changes, history, notes = [], [], []
    for key, name in names.items():
        old, new = [p["firmware_index"].get(key, {}).get("releases", []) for p in (before, after)]
        if old != new:
            previous, latest = [get_latest_active_release(items) or {} for items in (old, new)]
            if previous.get("version") != latest.get("version"):
                row = [name, previous.get("version"), latest.get("version"), latest.get("released_time")]
                changes.append("| " + " | ".join(literal(v or "—") for v in row) + " |")
            else:
                history.append(literal(name))

        health = status["device_health"][key]
        messages = list(discovery.get(key, []))
        if health["status"] not in HEALTHY:
            messages.insert(0, health["status"] + ": " + health["last_error_reason"])
        if messages:
            details = "; ".join(literal(message) for message in messages)
            notes.append(f"- {literal(name)} — {details}")

    lines = ["## Daily firmware sync", "", f"{len(names)} devices checked at {status['last_run_utc']}.", ""]
    if changes:
        lines.extend(["| Device | Previous | Current | Released |", "| --- | --- | --- | --- |", *changes])
    else:
        lines.append("No changes to latest firmware versions.")
    if history:
        lines.extend(["", "History or metadata only for " + ", ".join(history) + "."])
    if notes:
        lines.extend(["", "### Source health and discovery notes", "", *notes])
    return "\n".join(lines) + "\n"
