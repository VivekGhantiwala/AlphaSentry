import { stubHistoricalBars } from './history-fixture';
import { expect, test } from '@playwright/test';
import { chain } from '../src/test/options-fixture';

test.beforeEach(async ({ page }) => {
  await page.route('**/api/market/status', route => route.fulfill({ json: {
    catalog_count: 2, counts: { cash: 2, index: 0, option: 0, future: 0 },
    catalog_as_of: '2026-10-30T12:00:00+00:00', history_configured: false, live_connected: false,
  } }));
  await page.route('**/api/instruments?**', route => route.fulfill({ json: {
    items: [ { id: 'NSE:INFY', exchange: 'NSE', symbol: 'INFY', name: 'Infosys Limited', kind: 'cash' },
      { id: 'NSE:TCS', exchange: 'NSE', symbol: 'TCS', name: 'Tata Consultancy Services', kind: 'cash' } ], next_cursor: null,
  } }));
  await page.route('**/api/research/**', route => route.fulfill({ json: {
    status: 'unavailable', data_mode: 'synthetic', as_of: '2026-10-30', symbol: 'NSE:INFY',
    dataset_id: null, model_id: null, experiment_id: null, prediction: null,
    assumptions: [], score_semantics: 'Not advice.', unavailable_reason: 'No saved model.',
  } }));
  await page.route('**/api/options/chain', route => route.fulfill({ json: chain }));
  await stubHistoricalBars(page);
  await page.goto('/');
});

test('quote, watchlist and exact-bar replay respond without remounting the chart', async ({ page }) => {
  const quote = page.getByTestId('selected-quote');
  await expect(quote).toBeVisible({ timeout: 5000 });
  const first = await quote.textContent();
  const chart = await page.getByTestId('price-chart').elementHandle();
  await page.getByRole('button', { name: /NSE:TCS Tata/ }).click();
  await expect(quote).not.toHaveText(first!);
  await page.getByRole('button', { name: 'Add to watchlist' }).click();
  await expect(page.getByRole('button', { name: 'Watch NSE:TCS' })).toBeVisible();
  await page.getByRole('button', { name: 'Watch NSE:INFY' }).click();
  await expect(quote).toHaveText(first!);
  await page.getByRole('button', { name: 'Replay chart' }).click();
  await page.getByLabel('Replay position').fill('50');
  await expect(page.getByTestId('bar-count')).toHaveText('50 bars');
  await expect(quote).not.toHaveText(first!);
  await page.getByRole('button', { name: 'Exit replay' }).click();
  await expect(quote).toHaveText(first!);
  expect(await chart!.evaluate(node => node.isConnected)).toBe(true);
});

test('historical quote comes from API; switching instruments clears stale values', async ({ page }) => {
  await page.route('**/api/bars/**', async route => {
    const symbol = decodeURIComponent(new URL(route.request().url()).pathname.split('/').at(-1)!);
    await route.fulfill({ json: { status: symbol === 'NSE:INFY' ? 'available' : 'unavailable',
      symbol, data_mode: 'historical', as_of: '2026-10-30', last_session: '2026-10-29',
      bars: symbol === 'NSE:INFY' ? [{ time: 1793232000, open: 1500, high: 1515, low: 1495, close: 1510, volume: 4000 }] : [],
      source: 'Licensed local export', licence_notes: 'Local use', price_adjustment: 'Adjusted', sha256: 'a'.repeat(64),
      unavailable_reason: symbol === 'NSE:INFY' ? null : 'No matching daily bars.',
    } });
  });
  await page.getByRole('button', { name: 'Refresh data', exact: true }).click();
  await expect(page.getByTestId('selected-quote')).toHaveText('1,510.00');
  await expect(page.getByText('Licensed local export', { exact: true })).toBeVisible();
  await expect(page.getByTestId('last-bar-date')).toHaveText('2026-10-29');
  await page.getByRole('button', { name: /NSE:TCS Tata/ }).click();
  await expect(page.getByTestId('selected-quote')).toHaveText('—');
  await expect(page.getByText('No matching daily bars.')).toBeVisible();
});

test('discovery filters reach API and catalog count comes from response', async ({ page }) => {
  await expect(page.getByTestId('catalog-count')).toHaveText('2 instruments');
  const request = page.waitForRequest(req => req.url().includes('/api/instruments?') && req.url().includes('kind=index') && req.url().includes('exchange=NSE'));
  await page.getByLabel('Instrument type').selectOption('index');
  await page.getByLabel('Exchange').selectOption('NSE');
  await request;
});

test('phone prioritizes chart, exposes discovery, and keeps provenance visible', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByText('REAL HISTORY', { exact: true })).toBeVisible();
  await expect(page.getByRole('searchbox')).not.toBeVisible();
  await page.getByRole('button', { name: 'Find instruments' }).click();
  await expect(page.getByRole('searchbox')).toBeFocused();
  await page.getByRole('button', { name: /NSE:TCS Tata/ }).click();
  await expect(page.getByRole('searchbox')).not.toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test('phone keeps saved instruments, section navigation and all chain columns reachable', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole('navigation', { name: 'Workspace sections' })).toBeVisible();
  await page.getByRole('button', { name: 'Find instruments' }).click();
  await expect(page.getByRole('button', { name: 'Watch NSE:INFY' })).toBeVisible();
  await page.getByRole('button', { name: 'Watch NSE:INFY' }).click();
  await page.getByText('Hypothetical option calculator', { exact: true }).click();
  await expect(page.getByRole('table', { name: 'Model option chain' })).toBeVisible();
  const chain = page.locator('.option-chain');
  expect(await chain.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
});

test('exiting replay restores the prior zoom instead of persisting a one-bar viewport', async ({ page }) => {
  const workspace = page.getByTestId('chart-workspace');
  await expect(workspace).toHaveAttribute('data-visible-range', /\d+:\d+/);
  const initialRange = await workspace.getAttribute('data-visible-range');

  const chart = page.getByTestId('price-chart');
  await chart.hover();
  await page.mouse.wheel(0, -400);
  await expect(workspace).not.toHaveAttribute('data-visible-range', initialRange!);
  const zoomedRange = await workspace.getAttribute('data-visible-range');

  await page.getByRole('button', { name: 'Replay chart' }).click();
  await page.getByLabel('Replay position').fill('1');
  await page.getByRole('button', { name: 'Exit replay' }).click();
  await expect(workspace).toHaveAttribute('data-visible-range', zoomedRange!);
});
