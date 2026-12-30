const {test, expect} = require('@playwright/test');
const data = require('../fixtures/browser-devices.json');
const latest = releases => releases.filter(r => r.active).sort((a,b) => b.version.localeCompare(a.version, undefined, {numeric:true}))[0];
const baseline = Object.fromEntries(Object.entries(data.firmware_index).map(([id, entry]) => [id, latest(entry.releases)?.version]).filter(([,version]) => version));

test.beforeEach(async ({page}) => {
  // Stable browser fixtures let management PRs add/remove real devices freely.
  const config = structuredClone(data.config);
  config.source_sync_status.last_run_utc = new Date().toISOString();
  for (const health of Object.values(config.source_sync_status.device_health)) health.last_success_utc = config.source_sync_status.last_run_utc;
  for (const [file, name, value] of [
    ['categories.js', 'CATEGORIES', data.categories],
    ['index.js', 'FIRMWARE_INDEX', data.firmware_index],
    ['config.js', 'TRACKER_CONFIG', config]
  ]) {
    await page.route(`**/devices/${file}`, route => route.fulfill({contentType:'application/javascript', body:`const ${name} = ${JSON.stringify(value)};`}));
  }
});

async function seedUnseen(page) {
  await page.addInitScript(snapshot => {
    if (!localStorage.getItem('firmware_tracker_seen_versions_v1')) {
      localStorage.setItem('firmware_tracker_seen_versions_v1', JSON.stringify(snapshot));
    }
  }, {...baseline, osmo_pocket_4p: '0.0', sony_a1ii: '0.0'});
}

const allDeviceCount = Object.values(data.config.device_source_types).filter(type => type !== 'static').length;

test('quiet days show a signal that rotates with the local date', async ({page}) => {
  await page.clock.setFixedTime(new Date(2026, 10, 22, 12));
  await page.goto('/');
  const signal = page.locator('#daily-signal');
  const quote = signal.locator('blockquote');
  await expect(signal).toBeVisible();
  await expect(quote).toHaveText(/“.+”/);
  const firstQuote = await quote.textContent();
  await page.reload();
  await expect(quote).toHaveText(firstQuote);
  await page.getByRole('button', {name:'All devices', exact:true}).click();
  await expect(signal).toBeHidden();
  await page.getByRole('button', {name:'Unseen releases only', exact:true}).click();
  await expect(quote).toHaveText(firstQuote);
  await page.clock.setFixedTime(new Date(2026, 10, 23, 12));
  await page.reload();
  await expect(quote).not.toHaveText(firstQuote);
  await expect(quote).toBeVisible();
});

test('tuning changes the signal and can return to today with reduced motion', async ({page}) => {
  await page.emulateMedia({reducedMotion: 'reduce'});
  await page.goto('/');
  const signal = page.locator('#daily-signal');
  const quote = signal.locator('blockquote');
  const today = await quote.textContent();
  const tune = page.getByRole('button', {name: 'Tune again'});
  const reset = page.getByRole('button', {name: 'Back to today'});
  await expect(reset).toBeHidden();
  for (let i = 0; i < 3; i++) {
    const palette = await signal.getAttribute('data-palette');
    await tune.click();
    await expect(signal).not.toHaveAttribute('data-palette', palette);
    await expect(quote).not.toHaveText(today);
    expect(await signal.evaluate(el => el.getAnimations({subtree: true}).length)).toBe(0);
  }
  await reset.click();
  await expect(quote).toHaveText(today);
  await expect(reset).toBeHidden();
  await expect(tune).toBeFocused();
});

test('search, category and empty state work together', async ({page}) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('heading', {name:'Firmware Tracker', exact:true})).toBeVisible();
  await expect(page.locator('header a')).toHaveCount(0);
  await expect(page.locator('#firmware-status-coverage')).toContainText(/devices checked \d{1,2} [A-Za-z]+ \d{4}/);
  await expect(page.locator('#device-list')).toBeHidden();
  await page.getByRole('button', {name:'All devices', exact:true}).click();
  await page.getByLabel('Search devices', {exact:true}).fill('pOcKeT');
  await expect(page.locator('tbody tr')).toHaveCount(1);
  await expect(page.locator('tbody')).toContainText('Osmo Pocket 4P');
  await page.getByLabel('Category', {exact:true}).selectOption('platforms');
  await expect(page.getByRole('heading', {name:'No matching devices'})).toBeVisible();
  await page.getByRole('button', {name:'Clear filters'}).click();
  await expect(page.locator('tbody tr')).toHaveCount(allDeviceCount);
  await expect(page.getByLabel('Search devices', {exact:true})).toBeFocused();
  expect(errors).toEqual([]);
});

test('sort controls are accessible on desktop and mobile', async ({page}, testInfo) => {
  await page.goto('/');
  await page.getByRole('button', {name:'All devices', exact:true}).click();
  await page.getByLabel('Sort by', {exact:true}).selectOption('date:desc');
  const firstDate = await page.locator('tbody tr').first().locator('[data-label="Released"]').textContent();
  expect(firstDate).not.toMatch(/unavailable|—/);
  await expect(page.locator('tbody tr').last().locator('[data-label="Released"]')).toHaveText(/Date unavailable|—/);
  if (testInfo.project.name === 'desktop') {
    await page.getByRole('button', {name:'Sort by device', exact:true}).focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('th[aria-sort="ascending"]')).toContainText('Device');
    await page.keyboard.press('Enter');
    await expect(page.locator('th[aria-sort="descending"]')).toContainText('Device');
    await expect(page.getByRole('button', {name:'Sort by device', exact:true})).toBeFocused();
  } else {
    await page.getByLabel('Sort by', {exact:true}).selectOption('name:desc');
    await expect(page.getByLabel('Sort by', {exact:true})).toHaveValue('name:desc');
  }
});

test('dialog prioritizes latest release and restores focus on Escape', async ({page}) => {
  await seedUnseen(page);
  await page.goto('/');
  await page.getByRole('button', {name:'Release details for Osmo Pocket 4P', exact:true}).click();
  const dialog = page.getByRole('dialog', {name:'Osmo Pocket 4P'});
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole('button', {name:'Close', exact:true})).toBeFocused();
  await expect(dialog.getByRole('link', {name:'Open official download page'})).toHaveCount(1);
  await expect(dialog.locator('.latest-release')).toContainText('01.01.71.31');
  await expect(dialog).not.toContainText('ARB:');
  await expect(dialog.locator('details')).not.toHaveAttribute('open');
  await dialog.locator('summary').click();
  await expect(dialog.locator('details')).toHaveAttribute('open');
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
  await expect(page.getByRole('button', {name:'Release details for Osmo Pocket 4P', exact:true})).toBeFocused();
});

test('modal keeps keyboard focus inside its controls', async ({page}) => {
  await seedUnseen(page);
  await page.goto('/');
  await page.getByRole('button', {name:'Release details for Osmo Pocket 4P', exact:true}).click();
  for (let i = 0; i < 6; i++) {
    await page.keyboard.press('Tab');
    expect(await page.evaluate(() => document.getElementById('modal').contains(document.activeElement))).toBe(true);
  }
});

test('mark one device seen preserves filters and other unseen releases', async ({page}) => {
  await seedUnseen(page);
  await page.goto('/');
  await expect(page.locator('#firmware-status-title')).toHaveText('2 unseen releases');
  await expect(page.locator('#daily-signal')).toBeHidden();
  await expect(page.locator('tbody tr')).toHaveCount(2);
  await page.getByLabel('Search devices', {exact:true}).fill('pocket');
  await page.getByRole('button', {name:'Release details for Osmo Pocket 4P', exact:true}).click();
  await page.getByRole('button', {name:'Mark as seen', exact:true}).click();
  await page.getByRole('button', {name:'Close', exact:true}).click();
  await expect(page.getByLabel('Search devices', {exact:true})).toHaveValue('pocket');
  await expect(page.getByRole('heading', {name:'No matching devices'})).toBeVisible();
  await page.getByRole('button', {name:'Clear filters'}).click();
  await expect(page.locator('tbody tr')).toHaveCount(1);
  await expect(page.locator('#firmware-status-title')).toHaveText('1 unseen release');
  await expect(page.getByLabel('Search devices', {exact:true})).toBeFocused();
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('firmware_tracker_seen_versions_v1')));
  expect(saved.osmo_pocket_4p).toBe('01.01.71.31');
  expect(saved.sony_a1ii).toBe('0.0');
  await page.getByRole('button', {name:'Mark all as seen'}).click();
  await expect(page.locator('#firmware-status-title')).toHaveText('No unseen releases');
  await expect(page.locator('#daily-signal')).toBeVisible();
  await expect(page.locator('#device-list')).toBeHidden();
  await expect(page.getByRole('button', {name:'All devices', exact:true})).toBeFocused();
});

test('switching device views keeps the page horizontally aligned', async ({page}) => {
  await seedUnseen(page);
  await page.goto('/');
  const positions = () => page.locator('.shell, .masthead, .toolbar').evaluateAll(elements =>
    elements.map(element => {
      const {x, width} = element.getBoundingClientRect();
      return {x, width};
    }));
  const before = await positions();
  await expect(page.locator('tbody tr')).toHaveCount(2);
  await page.getByRole('button', {name:'All devices', exact:true}).click();
  await expect(page.locator('tbody tr')).toHaveCount(allDeviceCount);
  expect(await positions()).toEqual(before);
  await page.getByRole('button', {name:'Unseen releases only', exact:true}).click();
  await expect(page.locator('tbody tr')).toHaveCount(2);
  expect(await positions()).toEqual(before);
});

test('stale source checks show their date and overdue status', async ({page}) => {
  await page.route('**/devices/config.js', async route => {
    const config = structuredClone(data.config);
    config.source_sync_status.last_run_utc = '2020-01-01T10:00:00Z';
    config.source_sync_status.device_health.osmo_pocket_4p.last_success_utc = '2020-01-01T10:00:00Z';
    await route.fulfill({contentType:'application/javascript', body:`const TRACKER_CONFIG = ${JSON.stringify(config)};`});
  });
  await page.goto('/');
  await expect(page.locator('header #firmware-status-meta')).toBeVisible();
  await expect(page.locator('#firmware-status-meta')).toContainText('2020');
  await expect(page.locator('#firmware-status-meta')).toContainText('Check overdue');
  await page.getByRole('button', {name:'All devices', exact:true}).click();
  const row = page.locator('tbody tr').filter({hasText:'Osmo Pocket 4P'});
  await expect(row).toContainText('Check overdue');
});

test('viewport has no horizontal overflow and history remains usable', async ({page}, testInfo) => {
  await seedUnseen(page);
  await page.goto('/');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  if (testInfo.project.name === 'desktop') {
    const heights = await page.locator('tbody tr').evaluateAll(rows => rows.map(row => row.getBoundingClientRect().height));
    expect(Math.max(...heights)).toBeLessThanOrEqual(72);
    expect(await page.locator('#table-container').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  }
  await page.screenshot({path: testInfo.outputPath('table.png'), animations:'disabled', fullPage:true});
  await page.getByRole('button', {name:'Release details for Osmo Pocket 4P', exact:true}).click();
  expect(await page.evaluate(() => document.getElementById('modal').scrollWidth <= document.getElementById('modal').clientWidth)).toBe(true);
  await page.screenshot({path: testInfo.outputPath('history.png'), animations:'disabled'});
  await page.getByRole('button', {name:'Close', exact:true}).click();
  await expect(page.getByRole('dialog')).not.toBeVisible();
});


test('source column links directly to the vendor and acknowledgement stays in details', async ({page}) => {
  await seedUnseen(page);
  await page.goto('/');
  const row = page.locator('tbody tr').filter({hasText:'Osmo Pocket 4P'});
  await expect(row.locator('[data-label="Source"]').getByRole('link', {name:'Official source for Osmo Pocket 4P'})).toHaveAttribute('href', data.config.device_download_pages.osmo_pocket_4p);
  await expect(row.locator('.badge.new')).toHaveAttribute('title', 'New since last seen');
  await expect(row.getByRole('button', {name:'Osmo Pocket 4P', exact:true})).toBeVisible();
  await row.getByRole('button', {name:'Release details for Osmo Pocket 4P'}).click();
  await page.getByRole('dialog').getByRole('button', {name:'Mark as seen', exact:true}).click();
  await page.getByRole('button', {name:'Close', exact:true}).click();
  await expect(page.locator('#firmware-status-title')).toHaveText('1 unseen release');
  await page.reload();
  await expect(row).toHaveCount(0);
  await page.getByRole('button', {name:'All devices', exact:true}).click();
  await expect(row).toBeVisible();
  await expect(row.locator('.badge.new')).toHaveCount(0);
});

test('coverage remains visible when there are no new releases and checks fail', async ({page}) => {
  const config = structuredClone(data.config);
  const current = new Date().toISOString();
  config.source_sync_status.last_run_utc = current;
  for (const health of Object.values(config.source_sync_status.device_health)) health.last_success_utc = current;
  config.source_sync_status.device_health.osmo_pocket_4p.status = 'transient_error';
  config.source_sync_status.device_health.sony_a1ii.last_success_utc = '2020-01-01T00:00:00Z';
  await page.route('**/devices/config.js', route => route.fulfill({contentType:'application/javascript', body:`const TRACKER_CONFIG = ${JSON.stringify(config)};`}));
  await page.goto('/');
  await expect(page.locator('#firmware-status-title')).toHaveText('No unseen releases');
  await expect(page.locator('#firmware-status-coverage')).toContainText('1 check failed');
  await expect(page.locator('#firmware-status-coverage')).toContainText('1 check overdue');
  await expect(page.locator('#firmware-status-coverage')).toHaveClass('source-warning');
  await page.getByRole('button', {name:'All devices', exact:true}).click();
  await page.getByLabel('Search devices', {exact:true}).fill('iOS');
  await expect(page.locator('#firmware-status-coverage')).toContainText('1 check failed');
});
