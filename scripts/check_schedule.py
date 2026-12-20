"""Skip the backup scan only when today's merged data is already published."""

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HELSINKI = ZoneInfo("Europe/Helsinki")
WORKFLOW = "update-and-deploy.yml"


def deployment_path(path):
    return path.startswith(("docs/", "data/", "scripts/")) or path in {
        "requirements.txt", f".github/workflows/{WORKFLOW}"
    }


def published_today(last_scan, head, now, api):
    if not last_scan:
        return False
    scan = datetime.fromisoformat(last_scan.replace("Z", "+00:00"))
    if scan.tzinfo is None or scan > now or scan.astimezone(HELSINKI).date() != now.astimezone(HELSINKI).date():
        return False
    runs = api(f"actions/workflows/{WORKFLOW}/runs?branch=main&event=push&status=success&per_page=1")
    if not runs["workflow_runs"]:
        return False
    run = runs["workflow_runs"][0]
    if run["conclusion"] != "success" or datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")) < scan:
        return False
    published = run["head_sha"]
    if published == head:
        return True

    comparison = api(f"compare/{published}...{head}?per_page=1")
    files = comparison["files"]
    # The compare API caps its file list. A truncated result cannot prove equivalence.
    return (comparison["status"] == "ahead" and len(files) < 300
            and not any(deployment_path(path) for file in files
                        for path in (file["filename"], file.get("previous_filename", ""))))


def github_api(endpoint):
    return json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{endpoint}"], timeout=30))


if __name__ == "__main__":
    try:
        data = json.loads(Path("data/devices.json").read_text(encoding="utf-8"))
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        skip = published_today(data["sources"]["sync_status"]["last_run_utc"], head,
                               datetime.now(timezone.utc), github_api)
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Could not verify publication ({type(exc).__name__}). Proceeding with backup scan.")
        skip = False
    print("Already published today." if skip else "Running backup scan.")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"run_now={str(not skip).lower()}", file=output)
