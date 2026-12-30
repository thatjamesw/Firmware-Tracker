const {test, expect} = require('@playwright/test');

const listing = 'https://www.epson.jp/dl_soft/readme/47299.htm';
const support = 'https://www.epson.eu/support';
const now = '2026-12-30T12:00:00Z';

test.use({timezoneId: 'America/Los_Angeles'});

async function openTracker(page, {url = listing, status = 'ok_empty', issues = [], verified = '2026-09-28T12:00:00Z'} = {}) {
  await page.clock.setFixedTime(new Date(now));
  const healthy = {status:'ok', last_success_utc:now};
  const health = {
    sony: {...healthy, status, selected_index:1, source_health:[{index:0, status:'not_listed', consecutive_failures:0}]},
    epson: {...healthy, selected_index:1, source_health:[{index:0, status:'not_listed', consecutive_failures:0}]},
    ninja: {status:'manual_fallback', manual_verified_utc:verified, last_error_reason:'HTTP 403'}
  };
  const config = {device_download_pages:{epson:support}, source_sync_status:{
    last_run_utc:now, device_health:health, issues, max_issue_streak_days:3
  }};
  const data = {epson:{releases:[{version:'OP09QA', active:true, released_time:'2026-11-11',
    evidence:{type:'epson_japan_firmware', source_url:url}}]}};
  const categories = {tracked:{title:'Tracked', devices:{sony:'Sony lens', epson:'Epson ET-8550', ninja:'Atomos Ninja V'}}};
  for (const [file, key, value] of [['config','TRACKER_CONFIG',config], ['categories','CATEGORIES',categories],
    ['index','FIRMWARE_INDEX',data]]) {
    await page.route(`**/devices/${file}.js`, route => route.fulfill({
      contentType:'application/javascript', body:`const ${key} = ${JSON.stringify(value)};`
    }));
  }
  await page.goto('/');
}

test('manual review age is visible on a quiet day and confirmed absence is explicit', async ({page}) => {
  await openTracker(page);
  const coverage = page.locator('#firmware-status-coverage');
  await expect(coverage).toHaveText(/Atomos Ninja V.*Attention required.*93 days ago/);
  await expect(coverage).toHaveClass(/source-warning/);
  await page.getByRole('button',{name:'All devices', exact:true}).click();
  const lens = page.locator('tr').filter({hasText:'Sony lens'});
  await expect(lens).toContainText('No firmware published');
  await expect(lens).not.toContainText('Fallback in use');
  const name = lens.getByRole('button',{name:'Sony lens', exact:true});
  await name.click();
  await expect(page.getByRole('dialog')).toContainText('No firmware published');
  await page.keyboard.press('Escape');
  await expect(name).toBeFocused();
});

test('Epson evidence and support are distinct and the calendar date survives a negative offset', async ({page}) => {
  await openTracker(page);
  await page.getByRole('button',{name:'All devices', exact:true}).click();
  const printer = page.locator('tr').filter({hasText:'Epson ET-8550'});
  await expect(printer.getByRole('link',{name:/Epson Japan/})).toHaveAttribute('href',listing);
  await expect(printer).toContainText('11 Nov 2026');
  await printer.getByRole('button',{name:/Release details/}).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('link',{name:/Epson Japan/})).toHaveAttribute('href',listing);
  await expect(dialog.getByRole('link',{name:/Epson EU/})).toHaveAttribute('href',support);
  await expect(dialog).toContainText('Released 11 Nov 2026');
});

test('invalid evidence cannot replace the official link and failed checks never claim absence', async ({page}) => {
  await openTracker(page, {url:listing+'.evil', status:'error',
    issues:[{device_id:'sony',vendor:'sony',reason:'Timed out',streak_days:3}]});
  await expect(page.locator('#source-banner')).toContainText('3 days');
  await expect(page.locator('#source-banner')).not.toContainText('runs');
  await page.getByRole('button',{name:'All devices', exact:true}).click();
  await expect(page.locator('tbody')).not.toContainText('No firmware published');
  await expect(page.locator('tbody a')).toHaveAttribute('href', support);
  await page.locator('#history-epson').click();
  await expect(page.getByRole('dialog').getByRole('link')).toHaveAttribute('href',support);
});

test('a current manual check clears attention while retaining the blocked source in details', async ({page}) => {
  await openTracker(page, {verified:now});
  await expect(page.getByRole('button',{name:'Needs attention 0'})).toBeDisabled();
  const coverage = page.locator('#firmware-status-coverage');
  await expect(coverage).toContainText('1 manually verified');
  await expect(coverage).not.toHaveClass(/source-warning/);
  await page.getByRole('button',{name:'Healthy 3'}).click();
  await page.getByRole('button',{name:'Atomos Ninja V', exact:true}).click();
  await expect(page.getByRole('dialog')).toContainText('HTTP 403');
  await expect(page.getByRole('dialog')).toContainText('Official version verified');
});
