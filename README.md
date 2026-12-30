# Firmware Tracker

Static firmware-tracking site that deploys on GitHub Pages and syncs from official vendor sources.

## How it works

- Source of truth: `data/devices.json`
- Schema: `data/devices.schema.json` (validated before sync)
- Official sync: `scripts/fetch_firmware_details.py`
  - DJI: downloads pages and release-notes PDFs
  - Sony: [Alpha Universe](https://alphauniverse.com/firmware/) with model-specific Sony CSCS fallbacks
  - Godox: official firmware listing pages
  - Apple: [Software Lookup](https://gdmf.apple.com/v2/pmv), [Developer RSS](https://developer.apple.com/news/releases/rss/releases.rss) and Apple Support
  - Atomos: official product-support firmware sections (device article based)
  - Bambu: official wiki release-history pages
  - TP-Link: official support/download firmware pages
  - PlayStation 5: official system software release notes
  - Pi-hole Core, Web, and FTL: stable releases from their official GitHub repositories
  - BYD Sealion 7: BYD Norway OTA release notes with BYD Denmark as a fallback
  - ASUS RT-AX86U: Asuswrt-Merlin stable releases from the exact model’s SourceForge RSS feed
  - Epson ET-8550: [Epson Europe downloads for macOS 27](https://www.epson.eu/en_EU/support/sc/epson-ecotank-et-8550/s/s1864?selected-os=macOS+Golden+Gate+27)
  - Creative software: Final Cut Pro (Finnish Mac App Store), DaVinci Resolve (Blackmagic Mac releases), Lightroom Classic (Adobe release notes) and Calibrite PROFILER (Mac downloads)
  - Static/manual entries for devices without stable public firmware feeds
- Generator: `scripts/generate_index.py`
- Generated browser assets:
  - `docs/devices/categories.js`
  - `docs/devices/index.js`
  - `docs/devices/config.js`
  - `docs/FIRMWARE_SUMMARY.md` (repo-friendly markdown snapshot)
- Frontend: `docs/index.html`

The ET-8550 has separate entries for firmware, the printer driver, Scan 2 and
Software Updater. The parser checks the selected macOS version and ignores
recovery tools. If Europe has no usable firmware entry, the tracker follows
the current Mac firmware link from [Epson Japan's EW-M973A3T catalogue](https://www.epson.jp/support/portal/download/ew-m973a3t.htm).
It requires the catalogue and detail versions to agree and the same
`FWCJ21TL_OP…dmg` package family as the [ET-8550 Download Center listing](https://download-center.epson.com/download/?device_id=ET-8550+Series&module_id=2a0731a9-41d2-4af8-9805-2552b6005325%3AOP09QA&os=MAC106-108&region=GB).
[Epson Japan's OP09QA notes](https://www.epson.jp/dl_soft/readme/47299.htm)
describe a shared package with changes for overseas models. Japanese dates
refer to the shared package. Confirm regional availability on the printer
or through Epson Software Updater. Use the local updater for installation.

When changing macOS targets, update both `selected-os` in the URL and `os` for
each Epson source. In Manage Devices, use the component name as the variant.

DaVinci Resolve tracks the standard edition and excludes beta releases.
Lightroom Classic retains the release month in the notes when Adobe omits
the day. The page edit date can differ from the actual release date.

Apple checks the public software catalogue first for iOS, macOS and HomePod mini 2.
The iOS bucket includes several product families, so the tracker filters by device.
watchOS starts with the developer feed. iOS, macOS and watchOS try the other feed
before falling back to Apple Support. Only stable releases qualify. For AirPods Pro 3,
the tracker uses community-maintained [AppleDB](https://github.com/littlebyteorg/appledb)
dates only when both earbuds match the build on Apple's support page. The support
page remains the fallback if AppleDB is unavailable or disagrees.

Sony checks all six models against one cached catalogue. The catalogue's dates
can differ from the original release dates. The tracker keeps known dates and
checks the model-specific CSCS page for new or undated versions. If CSCS lags
behind, the new version is shown with an unknown date until CSCS catches up.

Atomos currently returns HTTP 403 to the GitHub Actions runner. The Ninja V
source has a manually verified fallback release, dated in its source config.
When the fallback is used, the tracker labels the version **Manually verified**
and keeps the last successful live-check timestamp. Update the fallback release
after verifying a newer version on the official Atomos page; the live parser
takes priority whenever automated access is available again.

## Where to make changes

| Change | File |
| --- | --- |
| Scan command and publication options | `scripts/fetch_firmware_details.py` |
| Parallel scans | `scripts/scanning/pipeline.py` |
| Device edits and source previews | `scripts/scanning/management.py` |
| Per-device attempts and fallback order | `scripts/scanning/scanner.py`, `scripts/scanning/fallback.py` |
| Secondary checks and advisory findings | `scripts/scanning/verification.py`, `scripts/scanning/discovery.py` |
| Release decisions and shared types | `scripts/domain/decisions.py`, `scripts/domain/models.py` |
| Version comparisons, validation and history | `scripts/domain/releases.py` |
| Device and vendor health | `scripts/domain/health.py` |
| Adapter registry and manufacturer parsing | `scripts/sources/registry.py`, `scripts/sources/<vendor>.py` |
| HTTP retries, budgets and shared responses | `scripts/infrastructure/http.py` |
| Data validation, snapshots and atomic saves | `scripts/infrastructure/validation.py`, `scripts/infrastructure/repository.py` |
| Console, Actions and PR reports | `scripts/reporting/summary.py`, `scripts/reporting/sync_report.py` |
| Device filtering, sorting and freshness | `docs/firmware.js` |
| Version ordering and release selection | `docs/domain/releases.js` |
| Seen releases and dismissed warnings | `docs/storage.js` |
| Sortable table controls | `docs/ui/table.js` |
| Daily messages and tuning controls | `docs/signals.js` |
| Browser UI and event handling | `docs/app.js` |

The commands under `scripts/` connect the packages. The scanner collects one
observation per device. The domain code proposes an update in memory, keeping
the original observations and stored data intact. The CLI decides whether to
publish it. Both scans and edits validate the proposed JSON and compare the
original file contents immediately before replacing the file. If another edit
is detected, rerun the command against the newer data.

The `domain` package depends only on the Python standard library. Reporting
uses the domain types and returns strings. Keep vendor requests, file reads and
writes out of both packages. Source domains, default categories and required
fields live with their parser registrations in `sources/registry.py`.

Each scan creates a `ScanClient`. Its worker pool shares responses, request limits
and metrics within the scan. Each worker has a separate device deadline. Adapters
use `fetch_bytes` to access the client bound to their worker. Register parsers in
`ADAPTERS` using the common (device name, source, timeout) signature or wrap a
two-argument parser with `by_source`.

The browser loads the generated data before the native module entry point `app.js`. No bundler is required.

## Local usage

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p 'test_*.py' -v
python scripts/smoke_test_frontend.py
node --test tests/frontend.test.js
python scripts/fetch_firmware_details.py
python scripts/generate_index.py
python -m http.server 8765 --bind 127.0.0.1 --directory docs
```

Open [the local tracker](http://127.0.0.1:8765/) in a browser. Native modules require HTTP for local previews.

CI also lints workflows and audits Python and JavaScript dependencies. To run those checks locally:

```bash
.venv/bin/python -m pip install -r requirements-ci.txt
.venv/bin/actionlint .github/workflows/*.yml
.venv/bin/python -m pip_audit -r requirements.txt -r requirements-ci.txt
npm ci
npm audit
```

Dependabot checks for routine updates weekly on Monday: Python at 06:00, GitHub
Actions at 06:15, and npm at 06:30 Europe/Helsinki. Each ecosystem groups patch
updates separately from minor and major updates.
Dependabot security updates are enabled and open fix PRs when GitHub detects
vulnerable dependencies, independently of that schedule. Review each Dependabot
PR and merge it after the required `CI` / `test` check passes, or select
**Enable auto-merge** to let GitHub merge it once the check passes.

## Using the tracker

The tracker opens with devices that have unseen releases. Select **All devices**
to browse the watchlist or **Unseen releases only** to return to the updates view.
Search by name or category, select a category, or sort with the column buttons
on desktop or **Sort by** on any screen.
Filters and sort order stay in place when releases are marked as seen.

**New since last seen** means the latest release differs from the version last acknowledged in
this browser. It does not compare with firmware installed on your physical device.
The first visit establishes a baseline. **Mark all as seen** acknowledges the full
watchlist; **Mark as seen** in release details acknowledges one device. The
**Source** column links directly to the official vendor page; **Details** opens
the current release notes and acknowledgement action.

**Sources checked**, available in the check-coverage tooltip, shows the vendor
scan time independently of the site's build time. Devices without a successful
check in more than three days show **Check overdue**; devices with no recorded success show **Not checked yet**. A failed
source check is identified on its row even when a global issue banner is hidden.
The status summary shows the most recent successful check date as DD/MM/YYYY in
your local timezone, the number of devices checked on that date, and counts for
earlier recent checks, overdue and failed checks, and manual verifications.
These counts cover the full watchlist, independently of search and filters.
Release details include the exact last successful check and official download
link, with older releases collapsed below the latest release.

The release details dialog supports keyboard navigation and Escape. On closing,
focus returns to the device's details button, or search if the row was filtered out.
Seen status is browser-local; clearing site storage resets it.

Browser regression checks (development only; the deployed site has no npm runtime):

```bash
npm ci
npx playwright install chromium
npm run test:browser
```

These check desktop and mobile filtering, sorting, source freshness, seen status,
keyboard focus, and overflow against a local static server. CI runs the same suite.

## Manage devices without editing JSON

Open the repository’s Manage Devices workflow and choose **Run workflow**.
You need repository access to run it. [Manage Devices workflow](https://github.com/thatjamesw/Firmware-Tracker/actions/workflows/manage-devices.yml)

For a typical DJI device, fill in just:

- **Action:** add
- **Name:** the official model name, e.g. `Osmo Pocket 4P`
- **Category:** `Cameras` or `Drones`
- **Source URL:** the official product download page, e.g. `https://www.dji.com/global/downloads/products/osmo-pocket-4p`

Leave **Source** on `auto`. The ID is generated from the name. Pocket 4P is already
included in this repository; use `update` and ID `osmo_pocket_4p` for future changes.

The workflow checks the source, previews detected releases in its run summary,
validates the updated data, regenerates the site, and opens a pull request.
Review and merge that PR to publish the change. **Preview only** runs the same
checks without opening a PR. No GitHub credentials are stored in the website.
A failed source check leaves repository data unchanged and explains the failure
in the workflow log. Empty results require an explicit **allow** policy for new devices.

For **update** or **remove**, enter the existing device ID shown in the device's
**Release details**. Blank update fields keep their current values. Changing the
source URL replaces its old fallback URLs; advanced fallback configuration remains
available in JSON. Updating retains release history and rejects detected downgrades.
Removing a device removes its tracking configuration, history, and source-health entry.
Category titles can be existing titles or a new title. Empty categories may remain.
Rerun the form if a pending PR needs refreshing after another device PR merges.

Some vendors need a model or variant to avoid matching the wrong hardware:

| Vendor | Source URL | Model field | Variant field |
| --- | --- | --- | --- |
| DJI | Product downloads page | Optional exact source model name | — |
| Sony | Official support page | Model code, e.g. `ILCE-1M2` (or `mdl` in URL) | — |
| Godox | Firmware listing page | Exact listing title/model, e.g. `V860IIS Firmware` | — |
| Apple | Support article | AirPods model, if applicable | `ios`, `macos`, `watchos`, `airpods`, or `homepod` |
| Atomos | Product support page | — | Article ID, e.g. `NinjaVArticle` |
| Bambu | Wiki release-history page | — | Series, e.g. `P1` |
| TP-Link | Download page | Model, e.g. `Deco BE65` | Hardware version, e.g. `V2` |
| PlayStation | PS5 system software release notes | — | — |
| Pi-hole | Official Core, Web, or FTL GitHub releases page | — | — |
| BYD | BYD Norway or Denmark Sealion 7 OTA release notes | — | — |
| Asuswrt-Merlin | SourceForge RSS feed for the exact model’s `Release` folder | — | — |
| Manual | Official support page; select `static` | — | — |

Manual entries use **Manual version** (a version or `App-managed`) and optional
**Manual note**. Unsupported vendors require a new parser or a manual entry;
auto detection does not guess a firmware feed from an arbitrary product name.

The workflow reuses `FW_BOT_TOKEN` from the daily-sync setup below. Using that token
lets the generated PR trigger CI. If it falls back to `GITHUB_TOKEN`, GitHub may
suppress those follow-up workflows; use the bot token for the complete PR/CI flow.
Device PRs require review/merge and do not enable auto-merge themselves.

For local use, put those same fields in a JSON file and run:

```bash
python scripts/manage_devices.py --form-json device-form.json --dry-run
python scripts/manage_devices.py --form-json device-form.json
python scripts/generate_index.py
```

`data/devices.json` remains the source of truth. Set `url` for the scraper and
optionally set `page_url` for the public support link. The tracker uses `page_url`
first, then `url`. Sony entries with neither link use the model-specific CSCS page.
Release evidence keeps the original `source_url` for each firmware version.

Use `fallback_sources` as an ordered array, even for a single backup.
An HTTP 404 is always a failed request, even when `allow_empty` is enabled. The schema validates required vendor fields, including fallback
sources. Use `allow_regression` only for an intentional correction.
Godox sources use `page_count` to scan their category from page 1 through the
configured last page, stopping at the first matching product listing.

## Scan performance and parser checks

```bash
python scripts/fetch_firmware_details.py --dry-run --metrics-file /tmp/scan-metrics.json
node --test tests/frontend.test.js
```

Python 3.15 and Node 26 LTS are used for checks. Each scan shares downloads by URL,
including in-flight requests, and allows two requests per host. Cache data lives
only for the current process/scan; there is no persistent HTTP cache.
The fetcher retries temporary HTTP errors (408, 429, 500, 502, 503, 504) and network
failures, honors `Retry-After`, and uses jittered backoff. Permanent errors such as
403/404 are not retried. The workflow no longer reruns every healthy source after
one failure.

`--device-budget` defaults to 120 seconds across network waits, retries, and
fallbacks for a device. `--timeout` is the individual socket timeout. The network
budget is cooperative, not a hard cancellation of PDF parsing or an in-progress
socket read. Responses are limited to 32 MiB. Scan metrics include request count,
bytes, shared-cache hits, total elapsed time, and per-device fetch/parse time.
Network seconds are summed across concurrent requests and can exceed wall time.
The scheduled workflow uploads `scan-metrics.json` as a run artifact. Its Actions
summary lists updated devices, source failures, manual fallbacks, and scan timing,
including when strict regression checks fail. If the scan cannot complete, the
summary points to the failed step.

DJI, Apple, and Atomos use structural HTML parsing. DJI also recognizes release-note
filenames if layout classes change, resolves relative PDF links, tries another
PDF after extraction failures, and preserves wrapped release-note bullets.
The real Pocket 4P PDF fixture checks actual pypdf extraction offline.
Atomos upload-month paths are no longer presented as exact release dates. An
explicit unknown date stays unknown when historical metadata is merged.

## Secondary verification

A full scan records each attempted live endpoint in `device_health.source_health`.
The index is zero for the primary. Each record has its own check time, success time,
version and failure count. Unused endpoints retain their previous check times.
Three consecutive primary failures trigger review even when a fallback works.

On the first scan, on a version change, and after seven days, the scanner checks
the first distinct, unused live alternative within the existing device budget.
Use the endpoint timestamps to distinguish a saved comparison from a fresh one.
A disagreement holds the stored release and triggers another check on the next scan.
An unavailable optional check alone does not block a release. Static entries
never corroborate a version. Different Apple build identifiers for the same
version are diagnostic because builds can vary by hardware.

## Firmware discovery checks

After the normal scan, the **Discovery (advisory)** section in the Actions job
summary reports evidence worth reviewing. The same findings appear in the scan
log and in `scan-metrics.json` under `discovery`, keyed by device ID.
`discovery_seconds` measures this pass. It uses only completed downloads from
the current run and requires no new requests, services, secrets or runner cache.

- **Fallback** shows which source worked and why earlier attempts were skipped
  or failed. A secondary Sony lookup for release details is identified separately.
- **Manual checks** use the verification timestamp on the selected source.
  Review is recommended after 30 days, overdue after 60 and marked for attention
  after 90. Missing or invalid dates on manual fallbacks require review.
  A successful scan does not renew a manual verification. For the first 30 days,
  the tracker counts the verified device as healthy and keeps the automatic
  failure in its details. It returns to Needs attention when review is due.
- **Apple** compares the latest stable iOS, macOS and watchOS versions from the
  public asset catalogue and developer RSS feed. If one feed was unavailable or
  had no matching stable entry, the comparison is marked unavailable.
- **Download evidence** covers Godox model headings and downloads, DJI
  model-specific release note PDFs and TP-Link hardware-specific ZIPs.
  An explicit filename version can reveal a conflict with the parsed release
  or suggest a candidate when parsing fails. For Deco ZIPs with a six-digit
  build date, only that prefix of the full build is compared.

The first successful scan with matching evidence stores a digest and parsed
version in `sources.sync_status.device_health[device_id].firmware_fingerprint`.
Later scans flag changed evidence without a corresponding version change.
Query parameters, link order and unrelated page content are ignored. Failed
scans of a device retain its last good baseline. A file replaced at the same
path without a change in tracked page evidence may go undetected.

Check the device's official support page before acting on a discrepancy.
Advisories never change the normal release selection, source status or CI exit
code. Existing validation and regression checks still apply. Use the dry run
above to inspect findings without saving new baselines.

## GitHub Pages setup

1. Push this repo to GitHub.
2. In GitHub repository settings:
   - Pages -> Source: `GitHub Actions`
3. Require the `test` check from the `CI` workflow on `main` before merging.
4. Run workflow `Update and Deploy Firmware Tracker` once (manual dispatch). It
   proposes a sync PR; once merged, the push to `main` deploys the generated
   `docs/` artifact. Keep Pages on `GitHub Actions` to avoid a second branch-based deployment.
5. The Raspberry Pi dispatches the sync workflow daily at 06:45 Helsinki time.
   GitHub Actions checks at 07:37 Europe/Helsinki for a merged scan from today
   and a successful deployment of the current site inputs. It runs a backup scan
   if either is missing. Both times follow Finnish daylight saving time when the
   Pi is configured for Europe/Helsinki. Manual dispatch always runs, and required
   CI checks must pass before the sync PR auto-merges.
6. CI runs parser/schema tests and a frontend smoke test before generated changes are merged.

## Automated Testing (No Local Setup)

- The `CI` workflow keeps the required `test` check on every pull request. It lints workflows and runs `bash scripts/check_site.sh --tests` to validate the data, generate assets, smoke-test the site and run Python and JavaScript tests.
- Full CI also audits dependencies and runs desktop and mobile Chromium tests. These steps are skipped only if the diff against the PR base changes just `sources.sync_status` and its generated outputs. CI reproduces the assets at the recorded summary time and checks them byte for byte. Any uncertainty runs full CI.
- Run `python scripts/validate_data.py` offline to check the schema, source domains, IDs, release versions and health totals. Vendor parser fixtures live in `tests/fixtures/parser-sources.json` so removing a tracked device keeps parser coverage intact.
- The `Update and Deploy Firmware Tracker` workflow (`.github/workflows/update-and-deploy.yml`) scans on the schedule or on manual dispatch and deploys on relevant pushes to `main`.
  - skips a scheduled attempt only when today's scan is merged and the current site inputs are published
  - fetches official firmware data with regression guardrails enabled
  - regenerates browser assets + markdown summary
  - opens or updates the automation PR with version changes, history edits and source notes, then enables auto-merge
  - reports scan results and timing in the Actions summary, including failed scans
  - on relevant pushes to `main`, validates and builds with read-only repository access, then deploys in a separate Pages job

CI, sync, and device-management workflows all use Python 3.15. CI and device management use Node 26 LTS.
CI uses npm 12 for package installation and dependency auditing.

### Automated Sync PR Setup (One-time)

To run fully hands-off daily:

1. If your repository restricts actions with an allowlist, allow the refs used in
   the workflow for `peter-evans/create-pull-request` and
   `peter-evans/enable-pull-request-automerge`.
2. Add repository secret `FW_BOT_TOKEN` (fine-grained PAT):
   - Repository permissions: `Contents: Read and write`, `Pull requests: Read and write`
3. Branch protection for `main`:
   - Keep PR required and status checks required.
   - Set required approvals to `0` for full automation.

Recommended GitHub branch protection:

- Require pull request before merging to `main`
- Require the `test` status check provided by GitHub Actions (`CI` workflow).
- Disable direct pushes to `main` (except admins if you want an emergency path)

## Notes

- Includes DJI drones, Sony cameras, lighting devices, Apple software platforms, Atomos recorders, Bambu printers, and TP-Link network devices by default.
- DJI Mini 5 Pro currently uses:
  - primary: `https://www.dji.com/fi/mini-5-pro/downloads`
  - fallbacks: global, Finnish mobile and Download Center pages listed in `data/devices.json`
  - If no page yields firmware, the tracker reports a failed check and retains the previous releases.
- `Godox V860II (Sony)` is mapped to `V860IIS` firmware feed.
- `Amaran 300c` is set as app-managed (`Sidus Link`) via static/manual entry.
- BYD Sealion 7 reports published Nordic OTA releases and the multimedia build when listed. Rollout availability varies by market and vehicle.
- PlayStation and BYD release dates stay blank when the source provides no exact day.
- Sync runs in parallel with retry/backoff and records source health each run.
  - Default: app continues to serve last known good data even if a source fails.
  - Transient network failures (for example temporary DNS outages in CI) are tracked separately and do not raise persistent UI source-issue banners.
  - Per-device `allow_empty: true` can be used for feeds where no firmware is currently published; this avoids false-positive source alerts.
  - DJI skips stale release-note PDF links that return `404` and tries the remaining sources.
  - Release guardrail prevents replacing current data with an older "latest" release date unless `allow_regression: true` is set on that source.
  - Version-aware guardrails prioritize new firmware versions over stale vendor dates, reject apparent downgrades, and preserve previous release metadata when a parser can only see the latest row.
  - Parsers now extract ranked release candidates from official evidence (tables, visible text, links, filenames, and PDFs) before a shared resolver chooses the best firmware value.
  - Vendor HTML parsers use shared text/date/link helpers and tolerate common markup changes in Apple, Sony, Godox, Atomos, Bambu, and TP-Link pages.
  - Per-device and per-vendor health is tracked (`consecutive_failures`, `last_success_utc`, `last_error_type`) for better diagnostics.
  - Scheduled scans publish healthy updates and source health even when an individual lookup fails, retaining that device's last known good firmware. Schema validation and release guardrails remain enforced.
  - Optional strict mode: `python scripts/fetch_firmware_details.py --fail-on-regression` reports source regressions and exits nonzero before writing firmware data. Scheduled scans publish healthy updates and keep the last known good firmware for affected devices.
- UI is single-table for all devices and includes:
  - A firmware status summary that changes when unseen firmware is detected
  - Source issue banner when a vendor feed is failing (for example DJI parsing errors)
  - New-firmware status and row highlights based on what your browser has previously seen (`Mark as Seen` to clear)
  - `Release details` include an `Open official download page` link (landing page, not direct binary URL)
- Devices without configured sources are skipped.

### Parser contract

Every source adapter returns a list of releases with a nonempty string `version`,
a string `released_time`, an English `release_note.en` string, and a boolean
`active`. Dates, when present, must be valid ISO dates/timestamps. Missing dates
are accepted by default so verified new versions remain visible; `requires_date: true`
opts a source into strict date validation. Empty-result policy remains separate.
Vendor version patterns are checked before data is accepted. Optional evidence contains string `type`, `text`, and
an HTTP(S) `source_url`; optional confidence is a finite number from 0 to 1.
Candidates are scoped to the configured device by each adapter, then selected by
version, with confidence and evidence rank breaking ties for the same version.
Explicit current-version listings take priority over filename hints in Sony and
Atomos adapters. Static/manual sources may use descriptive versions and unknown dates.

The scan validates this contract before normalization. Invalid output follows the
same fallback and last-known-good path as other source failures. Offline tests
exercise every registered adapter through that boundary. HTTP 408/429 and
retryable server errors remain transient after retry exhaustion, allowing other
vendors' healthy updates to publish. Both scan and device-management data writes
use a unique temporary file and atomic replacement to preserve existing data if
writing fails.

TP-Link versions include their official build, for example `1.3.5 Build 26071712`,
so a new build with the same base version is a distinct release. Legacy entries
with TP-Link evidence and a `Build:` note migrate on a successful scan without
duplicating history. Existing visitors may see one initial unseen notification
for the expanded version. An explicit `allow_regression` correction retains
higher historical versions as inactive so the corrected version becomes latest.

### Source verification

If system trust fails for Apple's exact public catalogue URL, the scanner retries with
[Apple Root CA](https://www.apple.com/appleca/AppleIncRootCertificate.cer) from
`scripts/infrastructure/apple-root.pem`. The retry checks the hostname and certificate chain and refuses
redirects. The SHA-256 fingerprint is
`B0B1730ECBC7FF4505142C49F1295E6EDA6BCAED7E2C68C5BE91B5A11001F024`.
Review the root before its February 2035 expiry or if Apple rotates the chain.

Sony CSCS empty results require a matching model and a recognised no-update notice.
Once a release exists, an empty result retains history and raises a warning.
Manual fallback preserves the last successful live check and counts failed automatic scans.
