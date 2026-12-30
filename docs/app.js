import {compareReleasesDesc, getLatestActiveRelease} from "./domain/releases.js";
import {
  STALE_AFTER_MS, compareRows, filteredRows, formatAge, formatUtcAsLocalDateTime,
  getAllRows, getDeviceDownloadPage, getDeviceNameById, getSourceIssueSignature,
  sourceCoverage, sourceFreshness
} from "./firmware.js";
import {
  buildVersionSnapshot, detectNewFirmware, loadSeenSourceIssuesSignature,
  loadSeenVersions, saveSeenSourceIssuesSignature, saveSeenVersions
} from "./storage.js";
import {initSignalControls, tuneSignal} from "./signals.js";
import {tableBody} from "./ui/table.js";

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function sourceChecks(deviceId) {
  const health = TRACKER_CONFIG.source_sync_status?.device_health?.[deviceId];
  if (!health?.source_health?.length) return "";
  const labels = {
    ok: "Checked", ok_empty: "No firmware published", not_listed: "No listing",
    no_entries: "No result", error: "Failed", transient_error: "Temporarily unavailable",
    guardrail_rejected: "Needs review"
  };
  const verification = {confirmed: "Versions agree", conflict: "Versions disagree", unavailable: "Verification unavailable"};
  const comparison = health.source_health.find(source => source.comparison === health.verification && source.comparison);
  const compared = formatUtcAsLocalDateTime(comparison?.checked_utc);
  const status = verification[health.verification];
  const rows = health.source_health.map(source => {
    const endpoint = source.index === 0 ? "Primary" : `Backup ${source.index}`;
    const provider = source.type === "epson_japan_firmware" ? "Epson Japan"
      : source.type === "epson_downloads" ? "Epson EU" : endpoint;
    const used = source.index === health.selected_index ? " · Selected" : "";
    const checked = formatUtcAsLocalDateTime(source.checked_utc);
    return `<li><span>${provider}${used}</span><span>${escapeHtml(labels[source.status] || "Unknown")}</span>
      <time>${escapeHtml(checked || "Date unavailable")}</time></li>`;
  });
  return `<section class="source-checks" aria-label="Source checks"><h3>Source checks</h3>
    ${status ? `<p>${escapeHtml(status)}${compared ? " · " + escapeHtml(compared) : ""}</p>` : ""}<ul>${rows.join("")}</ul></section>`;
}

function initSourceBanner() {
  const banner = document.getElementById("source-banner");
  const text = document.getElementById("source-banner-text");
  const hideBtn = document.getElementById("hide-source-banner");
  const status = (TRACKER_CONFIG && TRACKER_CONFIG.source_sync_status) || {};
  const issues = Array.isArray(status.issues) ? status.issues : [];

  if (!issues.length) {
    banner.classList.remove("active");
    return;
  }
  const issueSignature = getSourceIssueSignature(issues);
  const seenSignature = loadSeenSourceIssuesSignature();
  if (issueSignature && seenSignature === issueSignature) {
    banner.classList.remove("active");
    return;
  }

  const previewItems = issues.slice(0, 3).map((item) => {
    const vendor = (item.vendor || "source").toUpperCase();
    const deviceName = getDeviceNameById(item.device_id || "");
    const reason = item.reason || item.status || "issue detected";
    const streak = Number(item.streak_days || 0);
    const streakText = streak > 1 ? ` (${streak} days)` : "";
    return `${vendor} / ${deviceName}: ${reason}${streakText}`;
  });
  const previewText = previewItems.join(" | ");
  const moreCount = issues.length - previewItems.length;
  const runText = status.last_run_utc ? ` Last check: ${formatUtcAsLocalDateTime(status.last_run_utc)}.` : "";
  const moreText = moreCount > 0 ? ` +${moreCount} more.` : "";
  const maxStreak = Number(status.max_issue_streak_days || 0);
  const prefix = maxStreak >= 3
    ? "Persistent source issues detected (3+ days)"
    : "Source issues detected";
  text.textContent = `${prefix}: ${previewText}.${moreText}${runText} Existing data is still shown.`;
  banner.classList.add("active");

  hideBtn.addEventListener("click", () => {
    if (issueSignature) saveSeenSourceIssuesSignature(issueSignature);
    banner.classList.remove("active");
  });
}


const uiState = {rows: [], unseen: new Set(), query: "", category: "", view: "unseen", attention: new Set(), sortKey: "category", sortDir: "asc"};
let returnFocusId = "";

function updateViews() {
  const now = Date.now();
  const attention = uiState.rows.filter(row => sourceFreshness(row.deviceId, now).warning);
  uiState.attention = new Set(attention.map(row => row.deviceId));
  const counts = {
    unseen: uiState.unseen.size, all: uiState.rows.length,
    checked: uiState.rows.length - attention.length, attention: attention.length
  };
  for (const button of document.querySelectorAll("[data-view]")) {
    const key = button.dataset.view;
    const count = counts[key];
    button.querySelector("span").textContent = count;
    button.setAttribute("aria-pressed", String(key === uiState.view));
    button.classList.toggle("needs-review", key === "attention" && count > 0);
    button.disabled = (key === "attention" || key === "checked") && count === 0;
  }
  return counts[uiState.view];
}

function updateFirmwareStatus() {
  const count = uiState.unseen.size;
  document.getElementById("firmware-status").classList.toggle("has-updates", count > 0);
  document.getElementById("firmware-status-title").textContent = count ? `${count} unseen release${count === 1 ? "" : "s"}` : "No unseen releases";
  document.getElementById("mark-updates-seen").hidden = !count;
  const coverage = sourceCoverage(uiState.rows);
  const coverageElement = document.getElementById("firmware-status-coverage");
  coverageElement.textContent = coverage.text;
  coverageElement.classList.toggle("source-warning", coverage.warning);
}

function markDeviceSeen(deviceId) {
  const row = uiState.rows.find(row => row.deviceId === deviceId);
  if (!row?.latest) return;
  const seen = loadSeenVersions();
  seen[deviceId] = row.latest.version;
  saveSeenVersions(seen);
  uiState.unseen.delete(deviceId);
  updateFirmwareStatus();
  renderTable();
}

const releaseDate = new Intl.DateTimeFormat("en-GB", {dateStyle: "medium", timeZone: "UTC"});

function displayReleaseDate(value) {
  // Firmware dates are calendar dates. A local offset must not move them to yesterday.
  const stamp = Date.parse(value);
  return Number.isFinite(stamp) ? releaseDate.format(stamp) : "Date unavailable";
}

function japanListing(release) {
  const evidence = release?.evidence;
  return evidence?.type === "epson_japan_firmware" &&
    /^https:\/\/www\.epson\.jp\/dl_soft\/readme\/\d+\.htm$/.test(evidence.source_url)
    ? evidence.source_url : "";
}

function emptyReleaseLabel(deviceId) {
  return TRACKER_CONFIG.source_sync_status?.device_health?.[deviceId]?.status === "ok_empty"
    ? "No firmware published" : "No release recorded";
}

function releaseMarkup(rel, latest = false) {
  const lines = String(rel.release_note?.en || "").split("\n").map(line => line.trim()).filter(Boolean);
  const note = lines.length && lines.every(line => /^[•-]\s/.test(line))
    ? `<ul class="release-notes">${lines.map(line => `<li>${escapeHtml(line.replace(/^[•-]\s*/, ""))}</li>`).join("")}</ul>`
    : `<p class="release-notes">${escapeHtml(lines.join("\n") || "No release notes available.")}</p>`;
  return `<section class="release-item${latest ? " latest-release" : ""}" aria-label="${latest ? "Latest release" : "Release"} ${escapeHtml(rel.version)}">
    ${latest ? '<span class="section-label">Latest release</span>' : ""}
    <h3 class="release-title">${escapeHtml(rel.version)}${!rel.active ? ' <span class="badge old">Inactive</span>' : ""}</h3>
    <p class="release-date">${rel.released_time ? `Released ${displayReleaseDate(rel.released_time)}` : "Release date unavailable"}</p>
    ${rel.arb != null && rel.arb !== "" ? `<p>Anti-rollback: ${escapeHtml(rel.arb)}</p>` : ""}
    ${note}
  </section>`;
}

function renderModal({deviceId, deviceName, releases, latest}, trigger) {
  const modal = document.getElementById("modal");
  const content = document.getElementById("modal-content");
  const pageUrl = getDeviceDownloadPage(deviceId);
  const listing = japanListing(latest);
  const older = [...releases].filter(rel => rel !== latest).sort(compareReleasesDesc);
  const freshness = sourceFreshness(deviceId);
  document.getElementById("modal-title").textContent = deviceName;
  content.innerHTML = `<div class="device-actions">
      ${listing ? `<a class="release-link" href="${escapeHtml(listing)}" target="_blank" rel="noopener noreferrer">Epson Japan firmware listing ↗</a>` : ""}
      ${pageUrl ? `<a class="release-link" href="${escapeHtml(pageUrl)}" target="_blank" rel="noopener noreferrer">${listing ? "Epson EU support" : "Open official download page"} <span aria-hidden="true">↗</span></a>` : ""}
      ${uiState.unseen.has(deviceId) ? '<button class="primary" id="mark-device-seen">Mark as seen</button>' : ""}
    </div>
    <p class="source-detail${freshness.warning ? " source-warning" : ""}">${escapeHtml(freshness.detail)}</p>
    ${latest ? releaseMarkup(latest, true) : `<p>${emptyReleaseLabel(deviceId)}. This device is being tracked.</p>`}
    ${older.length ? `<details class="older-releases"><summary>Older releases (${older.length})</summary>${older.map(rel => releaseMarkup(rel)).join("")}</details>` : ""}
    ${sourceChecks(deviceId)}
    <p class="device-id">Device ID: <code>${escapeHtml(deviceId)}</code></p>`;
  document.getElementById("mark-device-seen")?.addEventListener("click", event => {
    markDeviceSeen(deviceId);
    event.currentTarget.textContent = "Marked as seen";
    event.currentTarget.disabled = true;
    document.getElementById("close-modal").focus();
  });
  returnFocusId = trigger.id;
  modal.showModal();
  document.body.classList.add("dialog-open");
}

function renderTable() {
  const total = updateViews();
  const showDailySignal = uiState.view === "unseen" && total === 0;
  document.getElementById("device-list").hidden = showDailySignal;
  document.getElementById("daily-signal").hidden = !showDailySignal;
  if (showDailySignal) {
    tuneSignal();
    return;
  }
  const tbody = tableBody(uiState, renderTable);
  const rows = filteredRows(uiState.rows, uiState).sort((a,b) => compareRows(a,b,uiState.sortKey,uiState.sortDir));
  for (const row of rows) {
    const tr = document.createElement("tr");
    const unseen = uiState.unseen.has(row.deviceId);
    const freshness = sourceFreshness(row.deviceId);
    const japan = japanListing(row.latest);
    const pageUrl = japan || getDeviceDownloadPage(row.deviceId);
    tr.classList.toggle("row-new", unseen);
    tr.innerHTML = `<td data-label="Category">${escapeHtml(row.category)}</td>
      <td data-label="Device"><button class="device-name" id="name-${escapeHtml(row.deviceId)}" aria-haspopup="dialog">${escapeHtml(row.deviceName)}</button>${freshness.warning ? `<span class="source-warning" title="${escapeHtml(freshness.detail)}">${escapeHtml(freshness.label)}</span>` : ""}</td>
      <td data-label="Latest"><span class="latest-version">${escapeHtml(row.latest?.version || emptyReleaseLabel(row.deviceId))}</span>${unseen ? ' <span class="badge new" title="New since last seen" aria-label="New since last seen">New</span>' : ""}</td>
      <td data-label="Released">${row.latest ? displayReleaseDate(row.latest.released_time) : "—"}</td>
      <td data-label="Age">${escapeHtml(row.age == null ? "—" : formatAge(row.age))}</td>
      <td data-label="Source">${pageUrl ? `<a class="release-link source-link" href="${escapeHtml(pageUrl)}" target="_blank" rel="noopener noreferrer" aria-label="${japan ? "Epson Japan" : "Official"} source for ${escapeHtml(row.deviceName)}">${japan ? "Epson Japan" : "Official"} <span aria-hidden="true">↗</span></a>` : "—"}</td>
      <td data-label="Details"><button class="row-action" id="history-${escapeHtml(row.deviceId)}" aria-label="Release details for ${escapeHtml(row.deviceName)}">Details</button></td>`;
    for (const trigger of tr.querySelectorAll("button")) {
      trigger.addEventListener("click", () => renderModal(row, trigger));
    }
    tbody.appendChild(tr);
  }
  const container = document.getElementById("table-container");
  container.hidden = rows.length === 0;
  document.getElementById("empty-results").hidden = rows.length !== 0;
  document.getElementById("result-count").textContent = `${rows.length} of ${total} device${total === 1 ? "" : "s"}`;
  document.getElementById("clear-filters").hidden = !uiState.query && !uiState.category;
  document.getElementById("sort-order").value = `${uiState.sortKey}:${uiState.sortDir}`;
}

function initSourceFreshness() {
  const meta = document.getElementById("firmware-status-meta");
  const checked = TRACKER_CONFIG.source_sync_status?.last_run_utc;
  const local = formatUtcAsLocalDateTime(checked);
  const overdue = !local || Date.now() - Date.parse(checked) > STALE_AFTER_MS;
  meta.textContent = local ? `${local}${overdue ? " · Check overdue" : ""}` : "No scan recorded";
  meta.classList.toggle("source-warning", overdue);
  document.getElementById("firmware-status-coverage").title = local ? `Last scan · ${meta.textContent}` : meta.textContent;
  document.getElementById("firmware-status-title").title = "New since last seen in this browser. Installed versions are not tracked.";
}

function initApp() {
  uiState.rows = getAllRows();
  uiState.unseen = detectNewFirmware(uiState.rows);
  const categorySelect = document.getElementById("category-filter");
  const categories = [...new Map(uiState.rows.map(row => [row.categoryId, row.category])).entries()].sort((a,b) => a[1].localeCompare(b[1]));
  for (const [id, title] of categories) {
    const option = document.createElement("option");
    option.value = id;
    option.textContent = title;
    categorySelect.appendChild(option);
  }
  document.getElementById("device-search").addEventListener("input", event => {uiState.query = event.target.value; renderTable();});
  categorySelect.addEventListener("change", event => {uiState.category = event.target.value; renderTable();});
  initSignalControls();
  const allDevices = document.getElementById("toggle-device-view");
  function resetFilters() {
    uiState.query = uiState.category = "";
    document.getElementById("device-search").value = "";
    categorySelect.value = "";
  }
  for (const button of document.querySelectorAll("[data-view]")) {
    button.addEventListener("click", () => {
      uiState.view = button.dataset.view;
      resetFilters();
      renderTable();
    });
  }
  document.getElementById("sort-order").addEventListener("change", event => {
    [uiState.sortKey, uiState.sortDir] = event.target.value.split(":");
    renderTable();
  });
  document.getElementById("clear-filters").addEventListener("click", () => {
    resetFilters();
    renderTable();
    document.getElementById("device-search").focus();
  });
  document.getElementById("mark-updates-seen").addEventListener("click", () => {
    saveSeenVersions(buildVersionSnapshot(uiState.rows));
    uiState.unseen.clear();
    updateFirmwareStatus();
    renderTable();
    allDevices.focus();
  });
  const modal = document.getElementById("modal");
  document.getElementById("close-modal").addEventListener("click", () => modal.close());
  modal.addEventListener("click", event => {
    const rect = modal.getBoundingClientRect();
    if (event.target === modal && (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom)) modal.close();
  });
  modal.addEventListener("keydown", event => {
    if (event.key !== "Tab") return;
    const controls = [...modal.querySelectorAll('button:not([disabled]), a[href], summary, [tabindex="0"]')]
      .filter(element => element.getClientRects().length > 0);
    const first = controls[0], last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault(); last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault(); first.focus();
    }
  });
  modal.addEventListener("close", () => {
    document.body.classList.remove("dialog-open");
    const fallback = document.getElementById("device-list").hidden ? allDevices : document.getElementById("device-search");
    (document.getElementById(returnFocusId) || fallback).focus();
  });
  updateFirmwareStatus();
  initSourceBanner();
  initSourceFreshness();
  renderTable();
}

if (typeof document !== "undefined") initApp();

export {releaseMarkup};
