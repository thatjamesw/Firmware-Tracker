"""Use shorter CI only when the checked-out merge result is a reproducible health refresh."""

import json
import os
import subprocess
from datetime import datetime, timezone

from jsonschema import ValidationError

from generate_index import SUMMARY_FILE, render_assets
from infrastructure.validation import DATA_FILE, parse_data

ALLOWED = {"data/devices.json", "docs/devices/config.js", "docs/FIRMWARE_SUMMARY.md"}


def health_only(paths, before, after, read_bytes):
    if "data/devices.json" not in paths or not paths <= ALLOWED:
        return False
    old = before["sources"].get("sync_status", {})
    new = after["sources"].get("sync_status", {})
    if old == new or not new or old.keys() != new.keys():
        return False
    if old["device_health"].keys() != new["device_health"].keys():
        return False
    expected = before | {"sources": before["sources"] | {"sync_status": new}}
    if json.dumps(expected) != json.dumps(after):
        return False

    # Replay the generator at its recorded time, even if CI runs after midnight.
    stamp = read_bytes(SUMMARY_FILE).decode().splitlines()[2]
    now = datetime.strptime(stamp, "Generated (UTC): %Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return all(read_bytes(path) == content.encode() for path, content in render_assets(after, now).items())


def check(base):
    diff = subprocess.check_output(["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD"])
    paths = set(diff.decode().split("\0")) - {""}
    if not paths <= ALLOWED or "data/devices.json" not in paths:
        return False
    before = parse_data(subprocess.check_output(["git", "show", f"{base}:data/devices.json"]))
    after = parse_data(DATA_FILE.read_bytes())
    return health_only(paths, before, after, lambda path: path.read_bytes())


if __name__ == "__main__":
    try:
        fast = check(os.environ["BASE_SHA"])
    except (OSError, ValueError, ValidationError, KeyError, IndexError, subprocess.CalledProcessError) as exc:
        print(f"Could not verify health refresh ({type(exc).__name__}). Running full CI.")
        fast = False
    print("Verified health-only refresh." if fast else "Running full CI.")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"health_only={str(fast).lower()}", file=output)
