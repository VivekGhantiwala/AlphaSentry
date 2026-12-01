import { stubHistoricalBars } from './history-fixture';
import { expect, test, type Page } from '@playwright/test';

const instruments = [
  {
    id: 'NSE:ALPHA', exchange: 'NSE', symbol: 'ALPHA', name: 'Alpha Industries',
    kind: 'cash', underlying: null, expiry: null, strike: null, lot_size: null,
    option_type: null,
  },
  {
    id: 'NSE:BETA', exchange: 'NSE', symbol: 'BETA', name: 'Beta Systems',
    kind: 'cash', underlying: null, expiry: null, strike: null, lot_size: null,
    option_type: null,
  },
  ...Array.from({ length: 30 }, (_, index) => ({
    id: `NSE:FILLER${index}`,
    exchange: 'NSE',
    symbol: `FILLER${index}`,
    name: `Universe fixture ${index}`,
    kind: 'cash',
    underlying: null,
    expiry: null,
    strike: null,
    lot_size: null,
    option_type: null,
  })),
];

async function stubApi(page: Page) {
  await page.route('**/api/instruments?**', async (route) => {
    const query = new URL(route.request().url()).searchParams.get('query')?.toLowerCase() ?? '';
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        items: instruments.filter((item) =>
          `${item.symbol} ${item.name}`.toLowerCase().includes(query),
        ),
        next_cursor: null,
      }),
    });
  });
  await page.route('**/api/research/**', (route) => route.fulfill({
    contentType: 'application/json',
    body: JSON.stringify({
      data_mode: 'synthetic',
      as_of: '2026-10-30',
      dataset_id: null,
      experiment_id: null,
      model_id: null,
      score_semantics: 'Probability of positive next-session net return; not confidence or advice.',
      assumptions: ['Signal formed after session close.'],
      unavailable_reason: 'No validated daily dataset is configured.',
      status: 'unavailable',
      symbol: 'NSE:ALPHA',
      prediction: null,
    }),
  }));
}

test.beforeEach(async ({ page }) => {
  await stubApi(page);
  await stubHistoricalBars(page);
  await page.goto('/');
  await expect(page.getByTestId('price-chart')).toBeVisible();
});

test('restores zoom and drawings after an instrument round trip', async ({ page }) => {
  await page.getByRole('searchbox').fill('alpha');
  await page.getByRole('button', { name: /NSE:ALPHA/ }).click();
  await expect(page.getByRole('heading', { name: 'NSE:ALPHA' })).toBeVisible();

  const chart = page.getByTestId('price-chart');
  await chart.hover();
  await page.mouse.wheel(0, -700);

  const workspace = page.getByTestId('chart-workspace');
  await expect(workspace).toHaveAttribute('data-visible-range', /\d+:\d+/);
  const zoomedRange = await workspace.getAttribute('data-visible-range');

  await page.getByRole('button', { name: 'Add level' }).click();
  await expect(workspace).toHaveAttribute('data-drawing-count', '1');

  await page.getByRole('searchbox').fill('beta');
  await page.getByRole('button', { name: /NSE:BETA/ }).click();
  await expect(page.getByRole('heading', { name: 'NSE:BETA' })).toBeVisible();

  await page.getByRole('searchbox').fill('alpha');
  await page.getByRole('button', { name: /NSE:ALPHA/ }).click();
  await expect(page.getByRole('heading', { name: 'NSE:ALPHA' })).toBeVisible();
  await expect(workspace).toHaveAttribute('data-visible-range', zoomedRange!);
  await expect(workspace).toHaveAttribute('data-drawing-count', '1');
});

test('keeps a long desktop universe inside its own scrollable pane', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });

  const dimensions = await page.evaluate(() => {
    const results = document.querySelector('.instrument-results');
    return {
      pageHeight: document.documentElement.scrollHeight,
      viewportHeight: window.innerHeight,
      resultsClientHeight: results?.clientHeight ?? 0,
      resultsScrollHeight: results?.scrollHeight ?? 0,
    };
  });

  expect(dimensions.pageHeight).toBeLessThanOrEqual(dimensions.viewportHeight);
  expect(dimensions.resultsScrollHeight).toBeGreaterThan(dimensions.resultsClientHeight);
});

test('routine theme, indicator, and strike updates preserve chart DOM and focus', async ({ page }) => {
  const chart = page.getByTestId('price-chart');
  await chart.evaluate((element) => { (element as HTMLElement & { marker?: string }).marker = 'persistent'; });

  for (const name of ['Light theme', 'EMA 20', 'VWAP', 'Show strike']) {
    const control = page.getByRole('button', { name });
    const controlHandle = await control.elementHandle();
    await control.click();
    expect(await page.evaluate(
      (element) => document.activeElement === element,
      controlHandle!,
    )).toBe(true);
    expect(await chart.evaluate((element) =>
      (element as HTMLElement & { marker?: string }).marker,
    )).toBe('persistent');
  }

  await expect(page.getByTestId('chart-workspace')).toHaveAttribute('data-selected-strike', /\d+/);
});

test('historical mode disables intraday and reports unavailable bars', async ({ page }) => {
  await page.route('**/api/bars/**', route => route.fulfill({ json: {
    status: 'unavailable', data_mode: 'historical', symbol: 'NSE:INFY', as_of: '2026-10-30',
    last_session: null, bars: [], source: null, licence_notes: null, price_adjustment: null,
    sha256: null, unavailable_reason: 'Historical bars are not configured.',
  } }));
  await page.getByRole('button', { name: 'Refresh data', exact: true }).click();
  await expect(page.getByRole('button', { name: '5m', exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: '15m', exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: '1h', exact: true })).toBeDisabled();
  await expect(page.getByText('Historical bars are not configured.')).toBeVisible();
  await expect(page.getByRole('banner').getByText('REAL HISTORY', { exact: true })).toBeVisible();
});
