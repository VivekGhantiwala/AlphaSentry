import { stubHistoricalBars } from './history-fixture';
import { expect, test } from '@playwright/test';
import { chain, payoff, provenance } from '../src/test/options-fixture';

test.beforeEach(async ({ page }) => {
  await page.route('**/api/instruments?**', route => route.fulfill({ json: { items: [{
    id: 'NFO:ALPHA26DEC100CE', exchange: 'NFO', symbol: 'ALPHA26DEC100CE', name: 'ALPHA26DEC100CE',
    kind: 'option', underlying: 'ALPHA', expiry: '2026-12-31', strike: 100, lot_size: 25, option_type: 'CE',
  }], next_cursor: null } }));
  await page.route('**/api/research/**', route => route.fulfill({ json: {
    ...provenance, status: 'unavailable', symbol: 'NSE:ALPHA', prediction: null, unavailable_reason: 'No saved model.',
  } }));
  await page.route('**/api/options/chain', route => route.fulfill({ json: {
    ...chain, expiry: route.request().postDataJSON().expiry ?? chain.expiry,
  } }));
  await page.route('**/api/options/payoff', route => route.fulfill({ json: {
    ...payoff, payoff: route.request().postDataJSON().underlying_price === 120 ? -250 : 100,
  } }));
  await stubHistoricalBars(page);
  await page.goto('/');
  await page.getByText('Hypothetical option calculator', { exact: true }).click();
});

test('exact strike routing, expiry and IV edits keep chart session and focus', async ({ page }) => {
  await page.keyboard.press('Tab');
  await page.getByRole('searchbox').focus();
  expect(await page.getByRole('searchbox').evaluate(el => el.getAnimations().length)).toBe(0);
  await page.keyboard.type('ALPHA');
  await page.getByRole('button', { name: /NFO:ALPHA26DEC100CE/ }).click();
  await page.getByRole('button', { name: 'Open underlying' }).click();
  await page.getByRole('button', { name: 'Chart strike 100' }).click();
  await expect(page.getByRole('heading', { name: 'NSE:ALPHA', exact: true })).toBeVisible();
  await expect(page.locator('.instrument-bar')).toContainText('NFO:ALPHA26DEC100CE');
  const chart = page.getByTestId('price-chart');
  const handle = await chart.elementHandle();
  await chart.hover(); await page.mouse.wheel(0, -500);
  const workspace = page.getByTestId('chart-workspace');
  await expect(workspace).toHaveAttribute('data-selected-strike', '100');
  const range = await workspace.getAttribute('data-visible-range');
  await page.getByLabel('Assumed IV (%)').fill('30');
  await expect(page.getByRole('button', { name: 'Add CE 100' })).toBeVisible();
  await expect(page.getByLabel('Assumed IV (%)')).toBeFocused();
  await page.getByLabel('Model expiry').selectOption('2027-01-28');
  await expect(page.getByRole('button', { name: 'Add CE 100' })).toBeVisible();
  await expect(workspace).toHaveAttribute('data-visible-range', range!);
  expect(await handle!.evaluate(el => el.isConnected)).toBe(true);
});

test('reduced motion keeps phone options usable and numbers exact', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.getByLabel('Leg side').selectOption('-1');
  const add = page.getByRole('button', { name: 'Add CE 100' });
  await add.focus(); await page.keyboard.down('Enter');
  expect(await add.evaluate(el => getComputedStyle(el).transform)).toBe('none');
  await page.keyboard.up('Enter');
  await expect(page.getByTestId('scenario-payoff')).toHaveText('100.00');
  await page.getByLabel('Scenario underlying price').fill('120');
  await expect(page.getByTestId('scenario-payoff')).toHaveText('-250.00');
  expect(await page.getByTestId('scenario-payoff').evaluate(el => el.getAnimations().length)).toBe(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await expect(page.getByRole('table', { name: 'Expiry payoff data' })).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: '../build/visual/task-10-mobile.png', fullPage: true });
  await expect(page.getByText('REAL HISTORY', { exact: true })).toBeVisible();
  await page.getByText('Hypothetical option calculator', { exact: true }).click();
  await expect(page.getByRole('button', { name: 'Add CE 100' })).toHaveCount(0);
});

test('large lot-scaled payoff labels stay inside the plot', async ({ page }) => {
  await page.route('**/api/options/payoff', route => route.fulfill({ json: {
    ...payoff, curve: [{ price: 80, payoff: 225914.97 }, { price: 100, payoff: 225914.97 }, { price: 190, payoff: -70085.03 }],
  } }));
  await page.getByRole('button', { name: 'Add CE 100' }).click();
  await expect(page.getByTestId('scenario-payoff')).toBeVisible();
  const left = await page.locator('.payoff-stage svg').evaluate(svg =>
    Math.min(...Array.from(svg.querySelectorAll('text'), text => text.getBBox().x)),
  );
  expect(left).toBeGreaterThanOrEqual(0);
});
