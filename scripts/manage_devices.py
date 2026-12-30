#!/usr/bin/env python3
"""Validate device form inputs, preview one source, and prepare a repository change."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from infrastructure.http import ScanClient
from infrastructure.repository import DeviceSnapshot
from infrastructure.validation import DATA_FILE
from scanning.management import apply_change


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--form-json", type=Path, help="Read form inputs from JSON; otherwise use DEVICE_FORM_JSON")
    parser.add_argument("--data-file", type=Path, default=DATA_FILE)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    form = json.loads(args.form_json.read_text() if args.form_json else os.environ.get("DEVICE_FORM_JSON", "{}"))
    snapshot = DeviceSnapshot.load(args.data_file)
    with ScanClient(retries=2).bound():
        updated, report = apply_change(snapshot.payload, form)
    rendered = json.dumps(report, indent=2, ensure_ascii=True) + "\n"
    print(rendered)
    if args.report:
        args.report.write_text(rendered, encoding="utf-8")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(f"device_id={report['device_id']}\naction={report['action']}\n")
    if not args.dry_run:
        snapshot.save(updated)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
