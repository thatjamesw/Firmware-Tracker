"""Track independent endpoints without treating an unobserved source as successful."""

import hashlib
import json
from datetime import datetime, timedelta
from urllib.parse import urldefrag

from decisions import version
from releases import compare_versions


def configured_sources(source):
    if not source:
        return []
    backups = source.get("fallback_sources", [])
    if source.get("fallback_source"):
        backups = [source["fallback_source"]]
    return [source, *backups]


def source_id(source):
    # Editing or reordering backups must not transfer failure history.
    config = {k: v for k, v in source.items() if k not in ("fallback_source", "fallback_sources")}
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def alternate_index(sources, checked, pending):
    """A pending disagreement must be resolved by the original endpoints."""
    urls = {urldefrag(sources[i].get("url", ""))[0] for i in checked}
    for i, source in enumerate(sources):
        if i in checked or source["type"] == "static" or urldefrag(source.get("url", ""))[0] in urls:
            continue
        if not pending or source_id(source) in pending:
            return i
    return None


def check_sources(result, sources, observed, current, prior, now, probe):
    """Compare one other endpoint on change, on first scan and every seven days."""
    previous = {s["id"]: s for s in prior.get("source_health", [])}
    selected = result["used_source_index"]
    latest = version(result["releases"])
    checked = {r["used_source_index"]: r.copy() for r in observed}
    active_ids = {source_id(s) for s in sources if s["type"] != "static"}
    pending = set(prior.get("conflicting_sources", []))
    if not pending <= active_ids:
        pending.clear()
    backup = None
    if result["status"] == "ok" and latest and result["vendor"] != "static":
        # A date-enrichment attempt may already have fetched a second release.
        backup = next((i for i, attempt in checked.items()
                       if i != selected and attempt["status"] == "ok"
                       and source_id(sources[i]) != source_id(sources[selected])), None)
        if backup is None:
            backup = alternate_index(sources, checked, pending)
    if backup is not None:
        alternate = sources[backup]
        last = previous.get(source_id(alternate), {})
        stamp = last.get("checked_utc")
        due = not stamp or datetime.fromisoformat(now) - datetime.fromisoformat(stamp) >= timedelta(days=7)
        same_source = previous.get(source_id(sources[selected]), {}).get("index") == prior.get("selected_index")
        if backup in checked or due or not same_source or not last.get("comparison") or latest != version(current) or pending:
            if backup not in checked:
                checked[backup] = probe(alternate)
            other = checked[backup]
            found = version(other["releases"])
            pair = {source_id(sources[selected]), source_id(alternate)}
            if other["status"] != "ok" or not found:
                result["verification"] = "unavailable"
            elif compare_versions(latest, found) == 0:
                result["verification"] = "confirmed"
                if pair == pending:
                    pending.clear()
            else:
                pending = pair
                result.update(status="guardrail_rejected",
                              reason=f"Conflict: source {selected} reports {latest}, source {backup} reports {found}")
        else:
            result["verification"] = last["comparison"]
            result["comparison_utc"] = stamp

    if pending:
        result["conflicting_sources"] = sorted(pending)
        result["verification"] = "conflict"
        if result["status"] in {"ok", "ok_empty"}:
            result.update(status="guardrail_rejected",
                          reason="Unresolved conflict: waiting for both sources to agree")

    result["source_health"] = endpoint_records(sources, checked, previous, now, backup, result.get("verification"))


def endpoint_records(sources, checked, previous, now, backup, comparison):
    """Preserve timestamps and failure streaks for endpoints that were skipped."""
    records = []
    for i, source in enumerate(sources):
        if source["type"] == "static":
            continue
        key = source_id(source)
        old = previous.get(key, {})
        if i not in checked:
            if old:
                records.append({**old, "index": i})
            continue
        attempt = checked[i]
        success = attempt["status"] in {"ok", "ok_empty"}
        entry = dict(id=key, index=i, type=source["type"], checked_utc=now, status=attempt["status"],
                     last_success_utc=now if success else old.get("last_success_utc", ""),
                     consecutive_failures=0 if success else old.get("consecutive_failures", 0) + 1,
                     version=version(attempt["releases"]), reason=attempt["reason"][:200] if not success else "")
        if i == backup:
            entry["comparison"] = comparison
        records.append(entry)
    return records
