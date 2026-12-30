const {test} = require('node:test');
const assert = require('node:assert/strict');
const firmware = require('../docs/firmware.js');
const storage = require('../docs/storage.js');
const releases = require('../docs/domain/releases.js');
const signals = require('../docs/signals.js');
const {releaseMarkup} = require('../docs/app.js');

function app() {
  const values = new Map();
  globalThis.TRACKER_CONFIG = {};
  globalThis.localStorage = {getItem: k => values.get(k) ?? null, setItem: (k,v) => values.set(k,v)};
  return {...firmware, ...storage, ...releases, ...signals, releaseMarkup, TRACKER_CONFIG};
}
const row = (deviceId, version) => ({deviceId, latest: version ? {version} : null});

test('first visit establishes baseline without notifications', () => {
  const ctx = app();
  assert.equal(ctx.detectNewFirmware([row('camera','1.0')]).size, 0);
  assert.equal(ctx.loadSeenVersions().camera, '1.0');
});

test('existing visitor sees the first firmware release for a previously empty device', () => {
  const ctx = app();
  ctx.detectNewFirmware([row('camera','1.0'), row('newCamera', null)]);
  assert.equal(ctx.detectNewFirmware([row('camera','1.0'), row('newCamera','1.0')]).has('newCamera'), true);
});

test('marking current versions seen clears notifications', () => {
  const ctx = app();
  ctx.detectNewFirmware([row('camera','1.0')]);
  const rows = [row('camera','2.0')];
  const detection = ctx.detectNewFirmware(rows);
  assert.equal(detection.size, 1);
  ctx.saveSeenVersions(ctx.buildVersionSnapshot(rows));
  assert.equal(ctx.detectNewFirmware([row('camera','2.0')]).size, 0);
});

test('invalid dates remain last for either sort direction', () => {
  const ctx = app();
  const dated = {...row('known','1.0'), deviceName:'Known', latest:{version:'1.0',released_time:'2026-09-03'}};
  const unknown = {...row('unknown','1.0'), deviceName:'Unknown'};
  assert.ok(ctx.compareRows(unknown, dated, 'date', 'asc') > 0);
  assert.ok(ctx.compareRows(unknown, dated, 'date', 'desc') > 0);
});

test('filters combine category, search and unseen state', () => {
  const ctx = app();
  const rows = [{deviceId:'pocket', deviceName:'Osmo Pocket 4P', category:'Cameras', categoryId:'cameras'}, {deviceId:'phone', deviceName:'iOS', category:'Apple', categoryId:'apple'}];
  const state = {query:'POCKET', category:'cameras', view:"unseen", unseen:new Set(['pocket'])};
  assert.equal(ctx.filteredRows(rows,state).length, 1);
  assert.equal(ctx.filteredRows(rows,{...state,category:'apple'}).length, 0);
});

test('no successful source check is explicitly unknown', () => {
  const freshness = app().sourceFreshness('unknown');
  assert.equal(freshness.warning, true);
  assert.equal(freshness.label, 'Not checked yet');
});

test('recent source failures warn per device while successful checks remain clear', () => {
  const ctx = app();
  const now = Date.parse('2026-09-06T12:00:00Z');
  for (const status of ['ok', 'ok_empty', 'transient_error', 'error']) {
    ctx.TRACKER_CONFIG.source_sync_status = {device_health: {
      camera: {status, last_success_utc: '2026-09-06T11:00:00Z'}
    }};
    const freshness = ctx.sourceFreshness('camera', now);
    const failed = !['ok', 'ok_empty'].includes(status);
    assert.equal(freshness.warning, failed, status);
    assert.equal(freshness.label, failed ? 'Source issue' : '', status);
    assert.equal(freshness.detail.includes('Latest check failed; stored data is shown.'), failed, status);
  }
});

test('manual fallback shows its verification date without claiming a fresh source check', () => {
  const ctx = app();
  ctx.TRACKER_CONFIG.source_sync_status = {device_health: {
    atomos_ninja_v: {status: 'manual_fallback', last_success_utc: '2026-09-07T07:16:04Z',
      manual_verified_utc: '2026-09-28T10:16:00Z', last_error_reason: 'Atomos returned HTTP 403.'}
  }};
  const freshness = ctx.sourceFreshness('atomos_ninja_v', Date.parse('2026-09-28T12:00:00Z'));
  assert.equal(freshness.label, 'Manually verified');
  assert.equal(freshness.warning, false);
  assert.ok(freshness.detail.includes('HTTP 403'));
  assert.ok(freshness.detail.includes('Official version verified:'));
});

test('release notes are escaped and empty metadata omitted', () => {
  const markup = app().releaseMarkup({version:'1.0', active:true, release_note:{en:'<script>alert(1)</script>'}, arb:null});
  assert.ok(markup.includes('&lt;script&gt;'));
  assert.ok(!markup.includes('<script>'));
  assert.ok(!markup.includes('Anti-rollback'));
});

test('TP-Link build changes notify and choose the newest build', () => {
  const ctx = app();
  const oldVersion = '1.2.0 Build 20250101';
  const newVersion = '1.2.0 Build 20250102';
  ctx.detectNewFirmware([row('router', oldVersion)]);
  const rows = [row('router', newVersion)];
  const detection = ctx.detectNewFirmware(rows);
  assert.equal(detection.has('router'), true);
  ctx.saveSeenVersions(ctx.buildVersionSnapshot(rows));
  assert.equal(ctx.detectNewFirmware([row('router', newVersion)]).size, 0);
  const latest = ctx.getLatestActiveRelease([
    {version: oldVersion, active: true, released_time: '2026-02-01'},
    {version: newVersion, active: true, released_time: '2026-01-01'},
  ]);
  assert.equal(latest.version, newVersion);
});

test('inactive higher versions do not conceal an approved correction', () => {
  assert.equal(app().getLatestActiveRelease([
    {version: '2.0', active: false}, {version: '1.0', active: true},
  ]).version, '1.0');
});


test('metadata corrections do not mark an acknowledged version new', () => {
  const ctx = app();
  ctx.detectNewFirmware([row('camera', '2.0')]);
  const corrected = {...row('camera', '2.0'), latest: {version: '2.0', released_time: '2026-10-26'}};
  assert.equal(ctx.detectNewFirmware([corrected]).size, 0);
  assert.equal(ctx.detectNewFirmware([row('camera', '3.0')]).size, 1);
});

test('coverage reflects device checks rather than the global scan timestamp', () => {
  const ctx = app();
  const now = Date.parse('2026-11-03T12:00:00Z');
  const current = new Date(now - 86400000).toISOString();
  ctx.TRACKER_CONFIG.source_sync_status = {last_run_utc: new Date(now).toISOString(), device_health: {
    healthy: {status:'ok', last_success_utc:current},
    empty: {status:'ok_empty', last_success_utc:current},
    failed: {status:'error', last_success_utc:current},
    stale: {status:'ok', last_success_utc:'2020-01-01T00:00:00Z'},
    manual: {status:'manual_fallback', last_success_utc:current},
    recent: {status:'ok', last_success_utc:new Date(now - 2 * 86400000).toISOString()},
  }};
  const coverage = ctx.sourceCoverage(['healthy','empty','failed','stale','manual','recent','missing'].map(deviceId => ({deviceId})), now);
  const date = new Date(current).toLocaleDateString('en-GB', {dateStyle:'medium'});
  assert.equal(coverage.text, `2 devices checked ${date} · 1 checked recently · 1 check overdue · 1 check failed · 1 not checked yet · manual · Review required · Manual check date unavailable`);
  assert.equal(coverage.warning, true);
  assert.equal(ctx.sourceCoverage([{deviceId:'healthy'}], now).warning, false);
  assert.equal(ctx.sourceCoverage(['healthy', 'recent', 'manual'].map(deviceId => ({deviceId})), now).warning, true);
});

test('ET-8550 firmware history orders the build year and month before the day', () => {
  const ctx = app();
  const releases = ['OP28P8', 'OP16Q4', 'OP04Q6', 'OP09QA'].map(version => ({version, active: true}));
  assert.equal(ctx.getLatestActiveRelease(releases).version, 'OP09QA');
  assert.equal(ctx.getLatestActiveRelease(releases.slice(0, 3)).version, 'OP04Q6');
});

test('daily signals rotate through unique messages with two coffee themes per week', () => {
  const ctx = app();
  const signals = ctx.DAILY_SIGNALS;
  const sizes = ctx.SIGNAL_SETS.map(set => set.length);
  assert.ok(sizes.every(size => size === 100));
  assert.equal(new Set(signals).size, 700);
  const week = Array.from({length: 7}, (_, day) =>
    signals[ctx.dailySignalIndex(new Date(2026, 11, 20 + day))]);
  const [brewing, coffeeBreak] = ctx.SIGNAL_SETS.slice(3, 5);
  for (const theme of [brewing, coffeeBreak]) {
    assert.equal(week.filter(message => theme.includes(message)).length, 1);
  }
});

test('age stays in months until the first full year', () => {
  const {formatAge} = app();
  assert.deepEqual([359, 360, 364, 365].map(formatAge), ['11 months', '12 months', '12 months', '1 year']);
});

test('manual verification age escalates even when automatic checks keep running', () => {
  const ctx = app();
  const stamp = '2026-09-28T10:16:00Z';
  ctx.TRACKER_CONFIG.source_sync_status = {device_health: {
    camera: {status: 'manual_fallback', manual_verified_utc: stamp}
  }};
  for (const [days, label] of [[-1, 'Review required'], [30, 'Review recommended'],
    [60, 'Review overdue'], [93, 'Attention required']]) {
    const state = ctx.sourceFreshness('camera', Date.parse(stamp) + days * 86400000);
    assert.equal(state.label, label);
    if (days >= 0) assert.ok(state.detail.includes(days + ' days ago'));
  }
});

test('a successful fallback can surface degraded primary health and disagreements', () => {
  const ctx = app();
  const health = {status: 'ok', selected_index: 1, last_success_utc: '2026-12-30T08:00:00Z',
    source_health: [{index: 0, consecutive_failures: 4, reason: 'Timeout'}]};
  ctx.TRACKER_CONFIG.source_sync_status = {device_health: {lens: health}};
  const state = () => ctx.sourceFreshness('lens', Date.parse('2026-12-30T09:00:00Z'));
  assert.equal(state().label, 'Fallback in use');
  assert.match(state().detail, /4 consecutive/);
  Object.assign(health, {status: 'guardrail_rejected', verification: 'conflict', last_error_reason: 'Mismatch'});
  assert.equal(state().label, 'Sources disagree');
  assert.equal(state().detail, 'Mismatch');
});

test('checked and attention views partition visible devices and preserve category filters', () => {
  const ctx = app();
  const rows = ['a', 'b', 'c'].map(deviceId => ({deviceId, categoryId:deviceId === 'c' ? 'other' : 'cameras'}));
  const state = {query:'', category:'cameras', attention:new Set(['a','c'])};
  assert.deepEqual(ctx.filteredRows(rows, {...state, view:'checked'}).map(r=>r.deviceId), ['b']);
  assert.deepEqual(ctx.filteredRows(rows, {...state, view:'attention'}).map(r=>r.deviceId), ['a']);
  assert.equal(ctx.filteredRows(rows, {...state, view:'unseen', unseen:new Set()}).length, 0);
});


test('a verified manual fallback is informational until its next review is due', () => {
  const ctx = app();
  const now = Date.parse('2026-12-30T18:00:00Z');
  const rows = [{deviceId:'ninja'}];
  const ninja = {status:'manual_fallback', last_error_reason:'HTTP 403. Check manually.'};
  ctx.TRACKER_CONFIG.source_sync_status = {device_health:{ninja}};
  for (const age of [0, 29, 30, 60, 90, -1, null]) {
    ninja.manual_verified_utc = age == null ? 'invalid' : new Date(now - age * 86400000).toISOString();
    const due = age == null || age < 0 || age >= 30;
    const check = ctx.sourceFreshness('ninja', now);
    const summary = ctx.sourceCoverage(rows, now);
    assert.equal(check.warning, due);
    assert.equal(summary.warning, due);
    if (!due) {
      assert.equal(summary.text, '1 manually verified');
      assert.doesNotMatch(check.detail, /check manually/i);
    }
  }
});
