const SEEN_VERSIONS_KEY = "firmware_tracker_seen_versions_v1";
const SEEN_SOURCE_ISSUES_KEY = "firmware_tracker_seen_source_issues_v1";
export function loadSeenVersions() {
  try {
    const raw = localStorage.getItem(SEEN_VERSIONS_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch (_err) {
    return {};
  }
}

export function saveSeenVersions(versionsByDevice) {
  try {
    localStorage.setItem(SEEN_VERSIONS_KEY, JSON.stringify(versionsByDevice));
  } catch (_err) {
    // Ignore localStorage errors.
  }
}

export function loadSeenSourceIssuesSignature() {
  try {
    return localStorage.getItem(SEEN_SOURCE_ISSUES_KEY) || "";
  } catch (_err) {
    return "";
  }
}

export function saveSeenSourceIssuesSignature(signature) {
  try {
    localStorage.setItem(SEEN_SOURCE_ISSUES_KEY, signature);
  } catch (_err) {
    // Ignore localStorage errors.
  }
}

export function buildVersionSnapshot(rows) {
  const snapshot = {};
  for (const row of rows) {
    if (!row.latest) continue;
    snapshot[row.deviceId] = row.latest.version;
  }
  return snapshot;
}

export function detectNewFirmware(rows) {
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
