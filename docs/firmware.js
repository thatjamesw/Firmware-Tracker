const SEEN_VERSIONS_KEY = "firmware_tracker_seen_versions_v1";
const SEEN_SOURCE_ISSUES_KEY = "firmware_tracker_seen_source_issues_v1";
function loadSeenVersions() {
  try {
    const raw = localStorage.getItem(SEEN_VERSIONS_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch (_err) {
    return {};
  }
}

function saveSeenVersions(versionsByDevice) {
  try {
    localStorage.setItem(SEEN_VERSIONS_KEY, JSON.stringify(versionsByDevice));
  } catch (_err) {
    // Ignore localStorage errors.
  }
}

function loadSeenSourceIssuesSignature() {
  try {
    return localStorage.getItem(SEEN_SOURCE_ISSUES_KEY) || "";
  } catch (_err) {
    return "";
  }
}

function saveSeenSourceIssuesSignature(signature) {
  try {
    localStorage.setItem(SEEN_SOURCE_ISSUES_KEY, signature);
  } catch (_err) {
    // Ignore localStorage errors.
  }
}

function ageInDays(dateText) {
  if (!dateText) return null;
  const parsed = Date.parse(/^\d{4}-\d{2}-\d{2}$/.test(dateText) ? dateText + "T00:00:00Z" : dateText);
  if (Number.isNaN(parsed)) return null;
  const ms = Date.now() - parsed;
  return Math.floor(ms / (1000 * 60 * 60 * 24));
}

function formatAge(days) {
  if (days === null || Number.isNaN(days)) return "unknown";
  if (days <= 0) return "today";
  if (days === 1) return "1 day";
  if (days < 30) return `${days} days`;
  const months = Math.floor(days / 30);
  if (days < 365) return `${months} month${months === 1 ? "" : "s"}`;
  const years = Math.floor(days / 365);
  return `${years} year${years === 1 ? "" : "s"}`;
}

const UTC_TO_LOCAL_FORMATTER = (() => {
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
      timeZoneName: "short"
    });
  } catch (_err) {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short"
    });
  }
})();

function formatUtcAsLocalDateTime(utcIsoText) {
  if (!utcIsoText) return "";
  const parsed = new Date(utcIsoText);
  if (Number.isNaN(parsed.getTime())) return "";
  return UTC_TO_LOCAL_FORMATTER.format(parsed);
}

function versionSortKey(version) {
  const clean = String(version || "").trim().replace(/^v/i, "");
  // Keep the ET-8550 build order in sync with version_sort_key in scripts/domain/releases.py.
  const epson = clean.match(/^OP(\d{2})([A-Z])([1-9ABC])$/);
  if (epson) return [[0, "op"], [0, epson[2].toLowerCase()], [1, parseInt(epson[3], 16)], [1, Number(epson[1])]];
  const parts = clean.match(/\d+|[A-Za-z]+/g) || [];
  return parts.map((part) => /^\d+$/.test(part) ? [1, Number(part)] : [0, part.toLowerCase()]);
}

function compareVersionKeys(left, right) {
  const length = Math.max(left.length, right.length);
  for (let idx = 0; idx < length; idx += 1) {
    const a = left[idx] || [0, ""];
    const b = right[idx] || [0, ""];
    if (a[0] !== b[0]) return a[0] - b[0];
    if (a[1] < b[1]) return -1;
    if (a[1] > b[1]) return 1;
  }
  return 0;
}

function getLatestActiveRelease(releases) {
  const active = releases.filter((r) => r.active === true);
  if (!active.length) return null;
  return active.sort(compareReleasesDesc)[0];
}

function compareReleasesDesc(a, b) {
  const versionCompare = compareVersionKeys(versionSortKey(a.version), versionSortKey(b.version));
  if (versionCompare !== 0) return -versionCompare;
  const at = a.released_time ? new Date(a.released_time).getTime() : -1;
  const bt = b.released_time ? new Date(b.released_time).getTime() : -1;
  return bt - at;
}

function getAllRows() {
  const rows = [];
  for (const [categoryId, category] of Object.entries(CATEGORIES)) {
    for (const [deviceId, deviceName] of Object.entries(category.devices)) {
      if (TRACKER_CONFIG.device_source_types?.[deviceId] === "static") continue;
      const data = FIRMWARE_INDEX[deviceId];
      const releases = data && Array.isArray(data.releases) ? data.releases : [];
      const latest = releases.length ? getLatestActiveRelease(releases) : null;
      rows.push({
        categoryId,
        category: category.title,
        deviceId,
        deviceName,
        releases,
        latest,
        age: latest ? ageInDays(latest.released_time) : null
      });
    }
  }
  return rows;
}

function buildVersionSnapshot(rows) {
  const snapshot = {};
  for (const row of rows) {
    if (!row.latest) continue;
    snapshot[row.deviceId] = row.latest.version;
  }
  return snapshot;
}

function detectNewFirmware(rows) {
  const seen = loadSeenVersions();
  if (!Object.keys(seen).length) {
    saveSeenVersions(buildVersionSnapshot(rows));
    return new Set();
  }
  const unseen = new Set();
  for (const {deviceId, latest} of rows) {
    if (latest && seen[deviceId] !== latest.version) unseen.add(deviceId);
  }
  return unseen;
}

function getDeviceNameById(deviceId) {
  for (const category of Object.values(CATEGORIES || {})) {
    if (category && category.devices && category.devices[deviceId]) {
      return category.devices[deviceId];
    }
  }
  return deviceId;
}

function getSourceIssueSignature(issues) {
  if (!Array.isArray(issues) || !issues.length) return "";
  const normalized = issues
    .map((item) => ({
      vendor: String(item.vendor || "").toLowerCase(),
      device_id: String(item.device_id || "").toLowerCase(),
      status: String(item.status || "").toLowerCase(),
      reason: String(item.reason || "").toLowerCase()
    }))
    .sort((a, b) => {
      const ak = `${a.vendor}|${a.device_id}|${a.status}|${a.reason}`;
      const bk = `${b.vendor}|${b.device_id}|${b.status}|${b.reason}`;
      return ak < bk ? -1 : ak > bk ? 1 : 0;
    });
  return JSON.stringify(normalized);
}

const STALE_AFTER_MS = 3 * 24 * 60 * 60 * 1000;
const CHECK_DATE_FORMATTER = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit", month: "2-digit", year: "numeric"
});

function sourceState(deviceId, now) {
  const health = TRACKER_CONFIG.source_sync_status?.device_health?.[deviceId];
  const timestamp = Date.parse(health?.last_success_utc || "");
  const missing = !Number.isFinite(timestamp);
  const overdue = !missing && now - timestamp > STALE_AFTER_MS;
  const manual = health?.status === "manual_fallback";
  const failed = Boolean(health && !manual && !["ok", "ok_empty"].includes(health.status));
  return {health, timestamp, missing, overdue, manual, failed};
}

function sourceFreshness(deviceId, now = Date.now()) {
  const {health, missing, overdue, manual, failed} = sourceState(deviceId, now);
  if (manual) {
    const days = Math.floor((now - Date.parse(health.manual_verified_utc)) / 86400000);
    const verified = formatUtcAsLocalDateTime(health.manual_verified_utc || "");
    const review = !Number.isFinite(days) || days < 0 ? "Review required"
      : days >= 90 ? "Attention required" : days >= 60 ? "Review overdue"
      : days >= 30 ? "Review recommended" : "Manually verified";
    const reason = health.last_error_reason || "Automatic source check unavailable";
    return {
      warning: true,
      label: review,
      detail: `${verified ? `Official version verified: ${verified}${days >= 0 ? ` (${days} days ago)` : ""}. ` : ""}${reason} Automatic updates will resume when the source is accessible.`
    };
  }
  const primary = health?.source_health?.find(source => source.index === 0);
  const fallback = health?.selected_index > 0 && primary?.consecutive_failures > 0;
  const checked = formatUtcAsLocalDateTime(health?.last_success_utc);
  if (!failed && !missing && !overdue && fallback) {
    return {warning: true, label: "Fallback in use",
      detail: `Last successful check: ${checked}. Primary failed ${primary.consecutive_failures} consecutive checks. ${primary.reason}`};
  }
  if (!failed && !missing && !overdue && health?.verification === "unavailable") {
    return {warning: true, label: "Verification unavailable",
      detail: `Last successful check: ${checked}. The second source could not confirm this release.`};
  }
  if (health?.verification === "conflict") {
    return {warning: true, label: "Sources disagree", detail: health.last_error_reason};
  }
  return {
    warning: missing || overdue || failed,
    label: missing ? "Not checked yet" : overdue ? "Check overdue" : failed ? "Source issue" : "",
    detail: checked ? `Last successful check: ${checked}${failed ? ". Latest check failed; stored data is shown." : ""}` : "No successful source check has been recorded."
  };
}

function sourceCoverage(rows, now = Date.now()) {
  const counts = {overdue: 0, failed: 0, missing: 0, manual: 0};
  const recentChecks = [];
  for (const row of rows) {
    const {timestamp, manual, failed, missing, overdue} = sourceState(row.deviceId, now);
    if (manual) {
      counts.manual += 1;
      continue;
    }
    if (failed) counts.failed += 1;
    if (missing) counts.missing += 1;
    else if (overdue) counts.overdue += 1;
    else if (!failed) recentChecks.push(timestamp);
  }
  const parts = [];
  if (recentChecks.length) {
    const date = CHECK_DATE_FORMATTER.format(Math.max(...recentChecks));
    const checked = recentChecks.filter(timestamp => CHECK_DATE_FORMATTER.format(timestamp) === date).length;
    parts.push(`${checked} device${checked === 1 ? "" : "s"} checked ${date}`);
    const earlier = recentChecks.length - checked;
    if (earlier) parts.push(`${earlier} checked recently`);
  }
  if (counts.overdue) parts.push(`${counts.overdue} check${counts.overdue === 1 ? "" : "s"} overdue`);
  if (counts.failed) parts.push(`${counts.failed} check${counts.failed === 1 ? "" : "s"} failed`);
  if (counts.missing) parts.push(`${counts.missing} not checked yet`);
  if (counts.manual) parts.push(`${counts.manual} manually verified`);
  return {text: parts.join(" · ") || "No devices checked", warning: Boolean(counts.overdue || counts.failed || counts.missing)};
}

function filteredRows(rows, state) {
  const query = state.query.trim().toLowerCase();
  return rows.filter(row =>
    (!query || `${row.deviceName} ${row.category}`.toLowerCase().includes(query)) &&
    (!state.category || row.categoryId === state.category) &&
    (state.view !== "unseen" || state.unseen.has(row.deviceId)) &&
    (state.view !== "attention" || state.attention.has(row.deviceId)) &&
    (state.view !== "checked" || !state.attention.has(row.deviceId))
  );
}

function compareRows(a, b, key, direction) {
  let av, bv;
  if (key === "version") {
    av = a.latest?.version || null;
    bv = b.latest?.version || null;
  } else if (key === "date") {
    av = Date.parse(a.latest?.released_time);
    bv = Date.parse(b.latest?.released_time);
    av = Number.isFinite(av) ? av : null;
    bv = Number.isFinite(bv) ? bv : null;
  } else if (key === "age") {
    av = a.age;
    bv = b.age;
  } else {
    av = key === "category" ? a.category : a.deviceName;
    bv = key === "category" ? b.category : b.deviceName;
  }
  // Unknown dates and versions always stay last, in either direction.
  if (av == null && bv != null) return 1;
  if (bv == null && av != null) return -1;
  let result = 0;
  if (av != null && bv != null) {
    if (key === "version") result = compareVersionKeys(versionSortKey(av), versionSortKey(bv));
    else if (typeof av === "string") result = av.localeCompare(bv, undefined, {sensitivity: "base"});
    else result = av - bv;
  }
  return result ? (direction === "asc" ? result : -result) : a.deviceName.localeCompare(b.deviceName);
}

function getDeviceDownloadPage(deviceId) {
  const url = TRACKER_CONFIG.device_download_pages?.[deviceId] || "";
  return /^https?:\/\//i.test(url) ? url : "";
}
