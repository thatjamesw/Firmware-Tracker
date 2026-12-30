const {test, expect} = require('@playwright/test');
const fixture = require('../fixtures/browser-devices.json');

test.beforeEach(async ({page}) => {
  const now = '2026-12-30T12:00:00Z';
  await page.clock.setFixedTime(new Date(now));
  const config = structuredClone(fixture.config);
  const status = config.source_sync_status;
  status.last_run_utc = now;
  for (const health of Object.values(status.device_health)) health.last_success_utc = now;
  Object.assign(status.device_health.atomos_ninja_v, {
    status:'manual_fallback', manual_verified_utc:'2026-09-28T12:00:00Z', last_error_reason:'HTTP 403',
    source_health:[{index:0, status:'error', checked_utc:now}]
  });
  Object.assign(status.device_health.sony_a1ii, {
    verification:'confirmed', selected_index:0,
    source_health:[{index:0, status:'ok', checked_utc:now},
      {index:1, status:'ok', checked_utc:'2026-12-25T12:00:00Z', comparison:'confirmed'}]
  });
  status.device_health.apple_ios.verification = 'unavailable';
  for (const [file, name, value] of [['categories','CATEGORIES',fixture.categories],
    ['index','FIRMWARE_INDEX',fixture.firmware_index], ['config','TRACKER_CONFIG',config]]) {
    await page.route(`**/devices/${file}.js`, route => route.fulfill({
      contentType:'application/javascript', body:`const ${name} = ${JSON.stringify(value)};`
    }));
  }
  await page.goto('/');
});

test('quiet-day review filters include manual and unconfirmed devices, independent of seen releases', async ({page}, info) => {
  const review = page.getByRole('button',{name:/Needs attention 2/});
  const checked = page.getByRole('button',{name:/Healthy 3/});
  await expect(page.locator('#daily-signal')).toBeVisible();
  await review.focus();
  await page.keyboard.press('Enter');
  await expect(review).toHaveAttribute('aria-pressed','true');
  await expect(page.locator('tbody tr')).toHaveCount(2);
  await expect(page.locator('tbody')).toContainText('Verification unavailable');
  await expect(page.locator('tbody')).toContainText('Atomos Ninja V');
  await page.screenshot({path:info.outputPath('review.png'), animations:'disabled'});
  await page.getByRole('searchbox').fill('ninja');
  await expect(page.locator('#result-count')).toHaveText('1 of 2 devices');
  await checked.click();
  await expect(page.getByRole('searchbox')).toHaveValue('');
  await expect(page.locator('tbody tr')).toHaveCount(3);
  await expect(page.locator('tbody')).not.toContainText('Atomos');
  await page.getByRole('button',{name:'Unseen releases only'}).click();
  await expect(page.locator('#daily-signal')).toBeVisible();
});

test('detail shows when the backup actually confirmed the release', async ({page}, info) => {
  await page.getByRole('button',{name:/Healthy 3/}).click();
  await page.getByRole('button',{name:'Release details for Sony A1 II'}).click();
  const checks = page.getByRole('region',{name:'Source checks'});
  await expect(checks.locator('p')).toHaveText(/Versions agree.*(Dec 25|25 Dec)/);
  await expect(checks.locator('li').first()).toContainText('Primary · Selected');
  await expect(checks.locator('li').last()).toContainText('Backup 1');
  await expect(checks.locator('li').last()).toHaveText(/Dec 25|25 Dec/);
  await page.screenshot({path:info.outputPath('verification.png'), animations:'disabled'});
});

test('controls and cards fit narrow screens and search stays reachable while scrolling', async ({page}, info) => {
  const mobile = info.project.name === 'mobile';
  await page.setViewportSize(mobile ? {width:320,height:640} : {width:1024,height:610});
  await page.getByRole('button',{name:'All devices',exact:true}).click();
  const cards = page.locator('tbody tr');
  await expect(cards).toHaveCount(5);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize().width);
  if (mobile) expect((await cards.first().boundingBox()).height).toBeLessThan(210);
  await page.evaluate(() => window.scrollTo(0,document.body.scrollHeight));
  await expect(page.getByRole('searchbox')).toBeInViewport();
});

test('switching views restores the same device layout pixel for pixel', async ({page}) => {
  await page.emulateMedia({reducedMotion:'reduce'});
  const all = page.getByRole('button',{name:'All devices',exact:true});
  const list = page.locator('#table-container');
  await all.click();
  const before = await list.screenshot({animations:'disabled'});
  await page.getByRole('button',{name:/Needs attention/}).click();
  await expect(page.locator('tbody tr')).toHaveCount(2);
  await all.click();
  await expect(page.locator('tbody tr')).toHaveCount(5);
  const after = await list.screenshot({animations:'disabled'});
  expect(after.equals(before)).toBe(true);
});
