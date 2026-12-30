"""Compare the scanned data with the checkout and print the sync PR body."""

import json
import subprocess
from pathlib import Path

from infrastructure.validation import DATA_FILE
from reporting.sync_report import render_report


if __name__ == "__main__":
    before = json.loads(subprocess.check_output(["git", "show", "HEAD:data/devices.json"]))
    after = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    metrics = json.loads(Path("scan-metrics.json").read_text(encoding="utf-8"))
    print(render_report(before, after, metrics["discovery"]), end="")
