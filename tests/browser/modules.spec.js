const {test, expect} = require('@playwright/test');

test('the generated site loads its modules and retains the table when filtering', async ({page}) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', response => {
    if (response.status() >= 400) errors.push(response.url());
  });
  await page.goto('/');
  await page.getByRole('button', {name:'All devices', exact:true}).click();
  const header = await page.locator('table thead').elementHandle();
  const search = page.getByRole('searchbox');
  await search.fill('no-match-xyz-12345');
  await expect(page.getByText('No matching devices')).toBeVisible();
  await search.clear();
  await expect(page.locator('tbody tr').first()).toBeVisible();
  expect(await header.evaluate(el => el === document.querySelector('table thead'))).toBe(true);
  expect(await page.evaluate(() => typeof window.renderTable)).toBe('undefined');
  expect(errors).toEqual([]);
});
