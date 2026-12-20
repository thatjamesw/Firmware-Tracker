const SEEN_VERSIONS_KEY = "firmware_tracker_seen_versions_v1";
const SEEN_SOURCE_ISSUES_KEY = "firmware_tracker_seen_source_issues_v1";
const ORIGINAL_SIGNALS = [
  "A quiet day is a good day to make something.",
  "The only thing flashing today is the coffee machine.",
  "Take something off standby. Maybe an idea.",
  "Good day to put your gear to work.",
  "The release notes can wait. Go make a little noise.",
  "Today’s greatest upgrade might be a walk.",
  "Every good project started as a tiny ‘what if?’",
  "Some days are for patches. Some days are for play.",
  "Give that half-finished project a second boot.",
  "Go make something worth a version two.",
  "The best discoveries rarely come with release notes.",
  "Brag a little. Even the smallest fix deserves a changelog.",
  "No restart required. A stretch is still a good idea.",
  "Go try the button you always wondered about.",
  "The first draft is allowed to look like a first draft.",
  "Your devices can sit this one out. Go get some daylight.",
  "Somewhere, a printer has decided that today is its day.",
  "Photograph the thing you walk past every morning.",
  "Five minutes of tinkering beats another hour of thinking about tinkering.",
  "A cable that works on the first try deserves a little ceremony.",
  "The light through your window has a different version every day.",
  "The best part of a side project is picking the next weird thing to try.",
  "Every time you label a cable, your future self gets a little gift.",
  "Try making the smallest version that still makes you smile.",
  "You can give one good idea an entire afternoon.",
  "The screwdriver you need is always in the drawer you checked first.",
  "Look for an interesting shadow. The rest of the photo can follow.",
  "Start with whatever’s already on your desk.",
  "The tiniest screw always has the biggest escape plan.",
  "There’s probably a shortcut on your favorite device that you’d actually use.",
  "Make the thing you’d be delighted to find in someone else’s workshop.",
  "A blank page is technically a very fast-loading interface.",
  "Use your favorite tool for something it was never marketed for.",
  "Tomorrow’s easy job might start with one small fix today.",
  "The spare cable has finally been vindicated.",
  "Go somewhere you can hear leaves moving.",
  "Try the version of the idea that takes ten minutes.",
  "Some days the whole victory is finding the right adapter.",
  "The old camera in the drawer still knows how to catch good light.",
  "A finished sketch can have wobbly lines.",
  "If you find the missing bit, check what it’s stuck to.",
  "Ask someone what they’ve been making lately.",
  "An empty afternoon is surprisingly good project material.",
  "The most optimistic word in any setup guide is ‘simply’.",
  "Take the longer route and see what’s changed.",
  "Build one small thing you can hand to somebody.",
  "A tidy workbench is its own kind of progress bar.",
  "Save a little attention for whatever catches your eye.",
  "Leave yourself a note about what finally worked.",
  "Somewhere in the house, a clock is still waiting for daylight saving to end.",
  "Put on a good record and do the easy part first.",
  "Give an old photo a second look. The interesting bit might be in the corner.",
  "A dedicated charging spot is a small luxury.",
  "Make something that only has to make sense to you.",
  "The little green light is doing a very good job of being green.",
  "Give yourself permission to follow the interesting question.",
  "One shelf, one drawer, one tiny win.",
  "The instruction manual probably has one genuinely good surprise in it.",
  "Go watch something that takes its own time.",
  "Let a happy accident have a second attempt.",
  "There’s a special satisfaction in putting the lid back on and having it fit.",
  "Your next favorite picture might already be on your camera.",
  "Give the idea a name you’ll remember tomorrow.",
  "The tape measure is somewhere measuring its own invisibility.",
  "Try changing just one thing and see what happens.",
  "A late start still leaves plenty of room for a good afternoon.",
  "An unlabelled switch is how every good workshop story begins.",
  "There’s a whole different view three steps to the left.",
  "Make a rough copy so the good materials can relax.",
  "A perfectly aligned label feels like a personal best.",
  "Spend a moment with the thing you fixed. It gets to keep working because of you.",
  "Take the photo before you tidy the table.",
  "The last ten percent of a battery has a flair for drama.",
  "A little curiosity travels well.",
  "A friend might be the exact right audience for your weird little prototype.",
  "The humble zip tie has saved more afternoons than it gets credit for.",
  "Go find a view that deserves a full minute.",
  "Today is a perfectly reasonable day to learn one small thing.",
  "There’s always one screw that wants a formal introduction.",
  "Revisit the place where you took a favorite photo.",
  "Keep the version that made you laugh.",
  "Every drawer of spare parts is a collection of very specific hopes.",
  "A few uninterrupted minutes can feel like a whole different day.",
  "Put the idea somewhere you can see it.",
  "A device that boots quietly has excellent manners.",
  "Try making a tiny improvement you’ll notice every morning.",
  "Sometimes the fun starts when the instructions run out.",
  "Today’s project can be as small as finding the right place for one thing.",
  "There is a hauntingly specific cable somewhere that fits exactly one thing.",
  "Go find out what the neighborhood sounds like with your headphones off.",
  "The first useful version is worth celebrating.",
  "Keep a photo of the messy middle. It tells a better story later.",
  "An old lens and new light make a good team.",
  "The box of spare screws is quietly training for its big moment.",
  "Pick up where you left off, even if it takes a minute to remember where that was.",
  "Some afternoons deserve a dedicated snack break.",
  "There’s a small thrill in hearing the problem disappear.",
  "Give your hands something interesting to do.",
  "A good question is a perfectly respectable project for the day.",
  "Look around for one thing that already works beautifully."
];

// Keep each set of openings and endings compatible in every combination.
function variations(openings, endings) {
  return openings.flatMap(opening => endings.map(ending => opening + " " + ending));
}

const SIGNAL_SETS = [
  ORIGINAL_SIGNALS,
  variations([
    "The missing hex key", "The last M3 screw", "The spare lens cap", "The short USB cable",
    "The tiny spring", "The SD card adapter", "The 10 mm socket", "The good pencil",
    "The camera’s rubber eyecup", "The little plastic clip"
  ], [
    "has entered witness protection.", "is somewhere inside the word ‘somewhere’.",
    "has a lovely new home under the fridge.", "will turn up when the replacement ships.",
    "has left the workshop to pursue a solo career.", "was last seen travelling at speed.",
    "is now part of the carpet.", "has outsmarted a fully grown adult.",
    "is hiding in the box marked ‘misc’.", "will be found by a bare foot."
  ]),
  variations([
    "Photograph a door handle", "Shoot a portrait of your coffee mug", "Photograph a staircase",
    "Frame a single leaf", "Photograph a familiar street", "Shoot a close-up of a tool",
    "Photograph your favourite chair", "Frame a bicycle", "Photograph a window", "Shoot a still life"
  ], [
    "as if it’s an album cover.", "from floor level.", "using only reflected light.",
    "with the subject right at the edge.", "in black and white.", "through a gap.",
    "as if it’s evidence.", "in the last light of the day.", "like a scene from a spy film.",
    "and leave half the frame empty."
  ]),
  variations([
    "Grind a touch finer.", "Grind a touch coarser.", "Try a little less water.",
    "Try a little more water.", "Brew a few degrees cooler.", "Use a gram less coffee.",
    "Use a gram more coffee.", "Try a slightly longer brew.", "Try a slightly shorter brew.",
    "Brew the same beans with different water."
  ], [
    "Does the sweetness change?", "Taste it again as it cools.", "Would you do it again?",
    "See how long the finish lasts.", "Keep everything else the same.", "What happens to the texture?",
    "Compare it with yesterday’s cup.", "Give the first sip a name.", "Can you still taste it a minute later?",
    "Note the result on the bag."
  ]),
  variations([
    "The grinder", "The kettle", "The coffee scale", "The filter paper", "The dripper",
    "The trusty coffee scoop", "The bag of beans", "The hand grinder", "The favourite mug",
    "The last coffee bean"
  ], [
    "has requested a quieter morning.", "knows exactly how late you are.",
    "has strong opinions about your water.", "has heard ‘one more click’ before.",
    "is still waiting for those notes of peach.", "thinks 0.1 grams is a big deal.",
    "has seen the spreadsheet.", "would like a word about the new espresso machine.",
    "remembers when this was just a drink.", "is taking the blind tasting very seriously."
  ]),
  variations([
    "Human firmware v2.1", "Weekend beta", "Monday morning patch", "Creative mode v3",
    "Workshop OS", "Brain update v1.1", "Photographer edition", "Afternoon hotfix",
    "Home office build", "Early access adulthood"
  ], [
    "now supports naps.", "adds undo for awkward waves.", "still requires snacks.",
    "fixes a bug where five minutes took two hours.", "now remembers why you came upstairs.",
    "adds a progress bar for finding your keys.", "now saves ideas before you fall asleep.",
    "ships with one extra hour of daylight.", "adds autofocus for unfinished projects.",
    "still misidentifies chairs as laundry baskets."
  ]),
  variations([
    "Sketch a tiny robot", "Design a gadget for a cat", "Draw a map of your desk",
    "Invent a new camera button", "Sketch a better cable holder", "Design a pocket-sized lamp",
    "Draw a coffee machine for the moon", "Sketch a case for your favourite tool",
    "Design a one-handed remote", "Draw a logo for your workshop"
  ], [
    "in sixty seconds.", "using only straight lines.", "on the back of a receipt.",
    "as if it’s 1978.", "with your other hand.", "without lifting your pen.",
    "in three different sizes.", "using only circles and squares.", "in the margins of a notebook.",
    "as if you’re pitching it to a six-year-old."
  ])
];

// Deal one from each set per round. A stride coprime to 100 visits every
// pairing before repeating and varies both halves of a prompt each round.
const DAILY_SIGNALS = ORIGINAL_SIGNALS.flatMap((_, round) =>
  SIGNAL_SETS.map((set, i) => set[(round * 37 + i * 13) % set.length])
);

function dailySignalIndex(date = new Date()) {
  // Convert the local calendar date to a day index so DST can't shift the rotation.
  const day = Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86_400_000;
  return (day % DAILY_SIGNALS.length + DAILY_SIGNALS.length) % DAILY_SIGNALS.length;
}

function tuneSignal(shuffle = false) {
  const today = dailySignalIndex();
  const signal = document.getElementById("daily-signal");
  let index = today;
  if (shuffle) {
    const current = Number(signal.dataset.index);
    // Change both the theme and the landscape on each retune.
    const channels = DAILY_SIGNALS.map((_, i) => i).filter(i =>
      i !== today && i % 4 !== current % 4 && i % SIGNAL_SETS.length !== current % SIGNAL_SETS.length
    );
    index = channels[Math.floor(Math.random() * channels.length)];
  }
  signal.dataset.index = index;
  signal.dataset.palette = index % 4;
  document.getElementById("signal-channel").textContent = `CH ${String(index + 1).padStart(3, "0")}`;
  const quote = document.getElementById("daily-signal-quote");
  quote.textContent = `“${DAILY_SIGNALS[index]}”`;
  document.getElementById("reset-signal").hidden = index === today;
  if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    signal.querySelectorAll(".signal-wave").forEach((wave, i) => {
      wave.animate([
        {opacity: 0, transform: "scale(.5)"},
        {opacity: 1, transform: "scale(1.15)"},
        {opacity: 1, transform: "scale(1)"}
      ], {duration: 950, delay: i * 120, fill: "backwards"});
    });
    quote.animate([{opacity: 0, transform: "translateY(8px)"}, {opacity: 1, transform: "none"}], 300);
  }
}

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

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function versionSortKey(version) {
  const clean = String(version || "").trim().replace(/^v/i, "");
  // Keep the ET-8550 build order in sync with version_sort_key in sources/common.py.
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
  return [...active].sort(compareReleasesDesc)[0];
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
      const sourceType =
        (TRACKER_CONFIG &&
          TRACKER_CONFIG.device_source_types &&
          TRACKER_CONFIG.device_source_types[deviceId]) ||
        "";
      if (sourceType === "static") continue;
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
  const current = buildVersionSnapshot(rows);
  const seen = loadSeenVersions();
  const seenKeys = Object.keys(seen);

  if (!seenKeys.length) {
    saveSeenVersions(current);
    return { newDeviceIds: new Set(), current, hasBaseline: false };
  }

  const newDeviceIds = new Set();
  for (const row of rows) {
    if (!row.latest) continue;
    if (seen[row.deviceId] !== row.latest.version) {
      newDeviceIds.add(row.deviceId);
    }
  }

  return { newDeviceIds, current, hasBaseline: true };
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
    const streakText = streak > 1 ? ` (${streak} runs)` : "";
    return `${vendor} / ${deviceName}: ${reason}${streakText}`;
  });
  const previewText = previewItems.join(" | ");
  const moreCount = issues.length - previewItems.length;
  const runText = status.last_run_utc ? ` Last check: ${status.last_run_utc}.` : "";
  const moreText = moreCount > 0 ? ` +${moreCount} more.` : "";
  const maxStreak = Number(status.max_issue_streak_days || 0);
  const prefix = maxStreak >= 3
    ? "Persistent source issues detected (3+ runs)"
    : "Source issues detected";
  text.textContent = `${prefix}: ${previewText}.${moreText}${runText} Existing data is still shown.`;
  banner.classList.add("active");

  hideBtn.addEventListener("click", () => {
    if (issueSignature) saveSeenSourceIssuesSignature(issueSignature);
    banner.classList.remove("active");
  });
}


const uiState = {rows: [], unseen: new Set(), query: "", category: "", unseenOnly: true, sortKey: "category", sortDir: "asc"};
let returnFocusId = "";
const STALE_AFTER_MS = 3 * 24 * 60 * 60 * 1000;
const CHECK_DATE_FORMATTER = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit", month: "2-digit", year: "numeric"
});

function sourceFreshness(deviceId, now = Date.now()) {
  const health = TRACKER_CONFIG.source_sync_status?.device_health?.[deviceId];
  if (health?.status === "manual_fallback") {
    const verified = formatUtcAsLocalDateTime(health.manual_verified_utc || "");
    const reason = health.last_error_reason || "Automatic source check unavailable";
    return {
      warning: true,
      label: "Manually verified",
      detail: `${verified ? `Official version verified: ${verified}. ` : ""}${reason} Automatic updates will resume when the source is accessible.`
    };
  }
  const lastSuccess = health?.last_success_utc || "";
  const timestamp = Date.parse(lastSuccess);
  const stale = !Number.isFinite(timestamp) || now - timestamp > STALE_AFTER_MS;
  const issue = health && !["ok", "ok_empty"].includes(health.status);
  const checked = formatUtcAsLocalDateTime(lastSuccess);
  return {
    warning: stale || Boolean(issue),
    label: !Number.isFinite(timestamp) ? "Not checked yet" : stale ? "Check overdue" : issue ? "Source issue" : "",
    detail: checked ? `Last successful check: ${checked}${issue ? ". Latest check failed; stored data is shown." : ""}` : "No successful source check has been recorded."
  };
}

function sourceCoverage(rows, now = Date.now()) {
  const counts = {overdue: 0, failed: 0, missing: 0, manual: 0};
  const recentChecks = [];
  for (const row of rows) {
    const health = TRACKER_CONFIG.source_sync_status?.device_health?.[row.deviceId];
    if (health?.status === "manual_fallback") {
      counts.manual += 1;
      continue;
    }
    const timestamp = Date.parse(health?.last_success_utc || "");
    const failed = health && !["ok", "ok_empty"].includes(health.status);
    if (failed) counts.failed += 1;
    if (!Number.isFinite(timestamp)) counts.missing += 1;
    else if (now - timestamp > STALE_AFTER_MS) counts.overdue += 1;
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
    (!state.unseenOnly || state.unseen.has(row.deviceId))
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

function getDeviceDownloadPage(deviceId) {
  const url = TRACKER_CONFIG.device_download_pages?.[deviceId] || "";
  return /^https?:\/\//i.test(url) ? url : "";
}

function releaseMarkup(rel, latest = false) {
  const lines = String(rel.release_note?.en || "").split("\n").map(line => line.trim()).filter(Boolean);
  const note = lines.length && lines.every(line => /^[•-]\s/.test(line))
    ? `<ul class="release-notes">${lines.map(line => `<li>${escapeHtml(line.replace(/^[•-]\s*/, ""))}</li>`).join("")}</ul>`
    : `<p class="release-notes">${escapeHtml(lines.join("\n") || "No release notes available.")}</p>`;
  return `<section class="release-item${latest ? " latest-release" : ""}" aria-label="${latest ? "Latest release" : "Release"} ${escapeHtml(rel.version)}">
    ${latest ? '<span class="section-label">Latest release</span>' : ""}
    <h3 class="release-title">${escapeHtml(rel.version)}${!rel.active ? ' <span class="badge old">Inactive</span>' : ""}</h3>
    <p class="release-date">${rel.released_time ? `Released ${escapeHtml(rel.released_time)}` : "Release date unknown"}</p>
    ${rel.arb != null && rel.arb !== "" ? `<p>Anti-rollback: ${escapeHtml(rel.arb)}</p>` : ""}
    ${note}
  </section>`;
}

function renderModal(deviceId, deviceName, releases) {
  const modal = document.getElementById("modal");
  const content = document.getElementById("modal-content");
  const pageUrl = getDeviceDownloadPage(deviceId);
  const latest = getLatestActiveRelease(releases);
  const older = [...releases].filter(rel => rel !== latest).sort(compareReleasesDesc);
  const freshness = sourceFreshness(deviceId);
  document.getElementById("modal-title").textContent = deviceName;
  content.innerHTML = `<div class="device-actions">
      ${pageUrl ? `<a class="release-link" href="${escapeHtml(pageUrl)}" target="_blank" rel="noopener noreferrer">Open official download page <span aria-hidden="true">↗</span></a>` : ""}
      ${uiState.unseen.has(deviceId) ? '<button class="primary" id="mark-device-seen">Mark as seen</button>' : ""}
    </div>
    <p class="source-detail${freshness.warning ? " source-warning" : ""}">${escapeHtml(freshness.detail)}</p>
    ${latest ? releaseMarkup(latest, true) : '<p>No published firmware yet. This device is being tracked.</p>'}
    ${older.length ? `<details class="older-releases"><summary>Older releases (${older.length})</summary>${older.map(rel => releaseMarkup(rel)).join("")}</details>` : ""}
    <p class="device-id">Device ID: <code>${escapeHtml(deviceId)}</code></p>`;
  document.getElementById("mark-device-seen")?.addEventListener("click", event => {
    markDeviceSeen(deviceId);
    event.currentTarget.textContent = "Marked as seen";
    event.currentTarget.disabled = true;
    document.getElementById("close-modal").focus();
  });
  returnFocusId = `history-${deviceId}`;
  modal.showModal();
  document.body.classList.add("dialog-open");
}

function renderTable() {
  const total = uiState.unseenOnly ? uiState.unseen.size : uiState.rows.length;
  const showDailySignal = uiState.unseenOnly && total === 0;
  document.getElementById("device-list").hidden = showDailySignal;
  document.getElementById("daily-signal").hidden = !showDailySignal;
  if (showDailySignal) {
    tuneSignal();
  }
  document.getElementById("toggle-device-view").textContent = uiState.unseenOnly ? "All devices" : "Unseen releases only";
  const table = document.createElement("table");
  const caption = document.createElement("caption");
  caption.className = "sr-only";
  caption.textContent = "Tracked firmware. Use the column buttons or Sort by to change the order.";
  table.appendChild(caption);
  const thead = document.createElement("thead");
  const hr = document.createElement("tr");
  const headers = [["Category", "category"], ["Device", "name"], ["Latest", "version"], ["Released", "date"], ["Age", "age"], ["Source", null], ["Details", null]];
  for (const [title, key] of headers) {
    const th = document.createElement("th");
    th.scope = "col";
    if (key) {
      const active = uiState.sortKey === key;
      if (active) th.setAttribute("aria-sort", uiState.sortDir === "asc" ? "ascending" : "descending");
      const button = document.createElement("button");
      button.className = "sort-button";
      button.id = `sort-${key}`;
      button.innerHTML = `${title} <span aria-hidden="true">${active ? (uiState.sortDir === "asc" ? "↑" : "↓") : "↕"}</span>`;
      button.setAttribute("aria-label", `Sort by ${title.toLowerCase()}`);
      button.addEventListener("click", () => {
        uiState.sortDir = uiState.sortKey === key && uiState.sortDir === "asc" ? "desc" : "asc";
        uiState.sortKey = key;
        renderTable();
        document.getElementById(`sort-${key}`).focus();
      });
      th.appendChild(button);
    } else th.textContent = title;
    hr.appendChild(th);
  }
  thead.appendChild(hr);
  table.appendChild(thead);
  const tbody = document.createElement("tbody");
  const rows = filteredRows(uiState.rows, uiState).sort((a,b) => compareRows(a,b,uiState.sortKey,uiState.sortDir));
  for (const row of rows) {
    const tr = document.createElement("tr");
    const unseen = uiState.unseen.has(row.deviceId);
    const freshness = sourceFreshness(row.deviceId);
    const evidence = row.latest?.evidence;
    const japan = evidence?.type === "epson_japan_firmware" &&
      /^https:\/\/www\.epson\.jp\/dl_soft\/readme\/\d+\.htm$/.test(evidence.source_url);
    const pageUrl = japan ? evidence.source_url : getDeviceDownloadPage(row.deviceId);
    tr.classList.toggle("row-new", unseen);
    tr.innerHTML = `<td data-label="Category">${escapeHtml(row.category)}</td>
      <td data-label="Device"><span class="device-name">${escapeHtml(row.deviceName)}</span>${freshness.warning ? `<span class="source-warning" title="${escapeHtml(freshness.detail)}">${escapeHtml(freshness.label)}</span>` : ""}</td>
      <td data-label="Latest"><span class="latest-version">${escapeHtml(row.latest?.version || "—")}</span>${unseen ? ' <span class="badge new" title="New since last seen" aria-label="New since last seen">New</span>' : ""}</td>
      <td data-label="Released">${escapeHtml(row.latest?.released_time || "Unknown")}</td>
      <td data-label="Age">${escapeHtml(row.age == null ? "—" : formatAge(row.age))}</td>
      <td data-label="Source">${pageUrl ? `<a class="release-link source-link" href="${escapeHtml(pageUrl)}" target="_blank" rel="noopener noreferrer" aria-label="Official source for ${escapeHtml(row.deviceName)}">${japan ? "Epson Japan" : "Official"} <span aria-hidden="true">↗</span></a>` : "—"}</td>
      <td data-label="Details"><button class="row-action" id="history-${escapeHtml(row.deviceId)}" aria-label="Release details for ${escapeHtml(row.deviceName)}">Details</button></td>`;
    tr.querySelector("button").addEventListener("click", () => renderModal(row.deviceId, row.deviceName, row.releases));
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  const container = document.getElementById("table-container");
  container.replaceChildren(table);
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
  uiState.unseen = detectNewFirmware(uiState.rows).newDeviceIds;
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
  const tune = document.getElementById("tune-signal");
  tune.addEventListener("click", () => tuneSignal(true));
  document.getElementById("reset-signal").addEventListener("click", () => {
    tuneSignal();
    tune.focus();
  });
  const toggleView = document.getElementById("toggle-device-view");
  toggleView.addEventListener("click", () => {
    uiState.unseenOnly = !uiState.unseenOnly;
    renderTable();
  });
  document.getElementById("sort-order").addEventListener("change", event => {
    [uiState.sortKey, uiState.sortDir] = event.target.value.split(":");
    renderTable();
  });
  document.getElementById("clear-filters").addEventListener("click", () => {
    uiState.query = uiState.category = "";
    document.getElementById("device-search").value = "";
    categorySelect.value = "";
    renderTable();
    document.getElementById("device-search").focus();
  });
  document.getElementById("mark-updates-seen").addEventListener("click", () => {
    saveSeenVersions(buildVersionSnapshot(uiState.rows));
    uiState.unseen.clear();
    updateFirmwareStatus();
    renderTable();
    toggleView.focus();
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
    const fallback = document.getElementById("device-list").hidden ? toggleView : document.getElementById("device-search");
    (document.getElementById(returnFocusId) || fallback).focus();
  });
  updateFirmwareStatus();
  initSourceBanner();
  initSourceFreshness();
  renderTable();
}

if (typeof document !== "undefined") initApp();
