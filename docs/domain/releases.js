export function versionSortKey(version) {
  const clean = String(version || "").trim().replace(/^v/i, "");
  // Keep the ET-8550 build order in sync with version_sort_key in scripts/domain/releases.py.
  const epson = clean.match(/^OP(\d{2})([A-Z])([1-9ABC])$/);
  if (epson) return [[0, "op"], [0, epson[2].toLowerCase()], [1, parseInt(epson[3], 16)], [1, Number(epson[1])]];
  const parts = clean.match(/\d+|[A-Za-z]+/g) || [];
  return parts.map((part) => /^\d+$/.test(part) ? [1, Number(part)] : [0, part.toLowerCase()]);
}

export function compareVersionKeys(left, right) {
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

export function getLatestActiveRelease(releases) {
  const active = releases.filter((r) => r.active === true);
  if (!active.length) return null;
  return active.sort(compareReleasesDesc)[0];
}

export function compareReleasesDesc(a, b) {
  const versionCompare = compareVersionKeys(versionSortKey(a.version), versionSortKey(b.version));
  if (versionCompare !== 0) return -versionCompare;
  const at = a.released_time ? new Date(a.released_time).getTime() : -1;
  const bt = b.released_time ? new Date(b.released_time).getTime() : -1;
  return bt - at;
}
