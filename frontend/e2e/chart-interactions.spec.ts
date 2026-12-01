import { expect, test, type Page } from '@playwright/test';
import type { IChartApi } from 'lightweight-charts';
import type { Bar } from '../src/domain/market';
import type { ChartController } from '../src/features/charts/useChartController';
import { stubHistoricalBars } from './history-fixture';

declare global { interface Window { chartProbe: { chart: IChartApi; controller: ChartController; mounts: number }; chartFixture: Bar[]; } }

async function setup(page: Page) {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.context().routeWebSocket(/.*/, socket => {
    if (['127.0.0.1', 'localhost', '[::1]'].includes(new URL(socket.url()).hostname)) socket.connectToServer();
    else socket.close();
  });
  await page.context().route('**/*', route => {
    const url = new URL(route.request().url());
    if (!['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)) return route.abort();
    if (url.pathname.startsWith('/api/')) return route.fulfill({ status: 503, json: { error: { message: 'No fixture for this route' } } });
    return route.continue();
  });
  // Test-only response instrumentation exposes the public native API, not library internals.
  // No production diagnostics or source changes are needed to measure fractional logical width.
  await page.route('**/src/features/charts/useChartController.ts', async route => {
    const response = await route.fetch();
    const source = await response.text();
    const anchor = 'const candles = chart.addSeries(';
    expect(source).toContain(anchor);
    await route.fulfill({ response, body: source.replace(anchor, 'window.chartProbe = { chart, mounts: (window.chartProbe?.mounts ?? 0) + 1 }; const candles = chart.addSeries(').replace('return controller;', 'window.chartProbe.controller = controller; return controller;') });
  });
  const items = ['INFY', 'ALPHA', 'BETA'].map(symbol => ({ id: `NSE:${symbol}`, symbol, exchange: 'NSE', name: `Synthetic fixture ${symbol}`, kind: 'cash' }));
  await page.route('**/api/instruments?**', route => {
    const query = new URL(route.request().url()).searchParams.get('query')?.toLowerCase() ?? '';
    return route.fulfill({ json: { items: items.filter(item => `${item.id} ${item.name}`.toLowerCase().includes(query)), next_cursor: null } });
  });
  await page.route('**/api/market/status', route => route.fulfill({ json: { catalog_count: 3, catalog_as_of: '2026-10-30', counts: { cash: 3 }, live_connected: false } }));
  await page.route('**/api/research/**', route => route.fulfill({ json: { data_mode: 'synthetic', as_of: '2026-10-30', status: 'unavailable', prediction: null, assumptions: [], unavailable_reason: 'Synthetic interaction fixture; no market evidence.' } }));
  await stubHistoricalBars(page);
  const loadedBars = page.waitForResponse(response => response.url().includes('/api/bars/'));
  await page.goto('/');
  const fixture = await (await loadedBars).json();
  await page.evaluate(bars => { window.chartFixture = bars; }, fixture.bars);
  await expect(page.getByTestId('bar-count')).toHaveText('180 bars');
  await expect(page.getByTestId('chart-workspace')).toHaveAttribute('data-visible-range', `${fixture.bars[0].time}:${fixture.bars.at(-1).time}`);
  await page.evaluate(() => {
    const label = document.createElement('div');
    label.textContent = 'SYNTHETIC FIXTURE · PRIVATE CHART CHECK';
    label.style.cssText = 'position:fixed;bottom:0;left:0;z-index:9999;background:#ff0;color:#000;font:11px monospace;pointer-events:none';
    document.body.append(label);
  });
  await settled(page);
  return errors;
}

const logical = (page: Page) => page.evaluate(() => window.chartProbe.chart.timeScale().getVisibleLogicalRange()!);
const width = async (page: Page) => { const range = await logical(page); return range.to - range.from; };
const settled = (page: Page) => page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));

async function drag(page: Page, delta: number) {
  const box = (await page.getByTestId('price-chart').boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + 120);
  await page.mouse.down();
  for (let i = 1; i <= 16; i++) {
    await page.mouse.move(box.x + box.width / 2 + delta * i / 16, box.y + 120);
    await settled(page);
  }
  await page.mouse.up();
  await settled(page);
}

test('continuous native drag preserves fractional width even beyond the history boundary', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors = await setup(page);
  await page.evaluate(() => window.chartProbe.chart.timeScale().setVisibleLogicalRange({ from: 20.25, to: 140.75 }));
  await settled(page);
  const initial = await width(page);
  expect(initial).toBeCloseTo(120.5, 5);
  await drag(page, 400);
  expect(await width(page)).toBeCloseTo(initial, 5);
  expect((await logical(page)).from).toBeLessThan(0);
  await drag(page, -200);
  expect(await width(page)).toBeCloseTo(initial, 5);
  const range = await logical(page);
  await page.evaluate(() => window.chartProbe.controller.setBars(window.chartFixture.map(bar => ({ ...bar }))));
  await settled(page);
  expect(await logical(page)).toEqual(range);
  for (const name of ['EMA 20', 'VWAP', 'Light theme']) await page.getByRole('button', { name, exact: true }).click();
  await expect.poll(() => logical(page)).toEqual(range);
  expect(errors).toEqual([]);
});

test('explicit controls and focused keyboard recover the chart without remounting', async ({ page }) => {
  const errors = await setup(page);
  const initial = await width(page);
  const mounts = await page.evaluate(() => window.chartProbe.mounts);
  await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  await expect.poll(() => width(page)).toBeLessThan(initial);
  await settled(page);
  const zoomed = await logical(page);
  await page.getByRole('button', { name: 'Pan left', exact: true }).click();
  await expect.poll(async () => (await logical(page)).from).toBeLessThan(zoomed.from);
  const chart = page.getByTestId('price-chart');
  await chart.focus();
  await page.keyboard.press('ArrowRight');
  await expect.poll(async () => (await logical(page)).from).toBeCloseTo(zoomed.from, 5);
  await page.keyboard.press('+');
  await settled(page);
  const narrower = await width(page);
  await page.keyboard.press('-');
  await settled(page);
  expect(await width(page)).toBeGreaterThan(narrower);
  await page.evaluate(() => window.chartProbe.chart.priceScale('right').applyOptions({ autoScale: false }));
  await page.keyboard.press('Home');
  await settled(page);
  expect(await page.evaluate(() => window.chartProbe.chart.priceScale('right').options().autoScale)).toBe(true);
  expect(await width(page)).toBeGreaterThan(narrower);
  const beforeTyping = await logical(page);
  await page.getByRole('spinbutton', { name: 'Level price', exact: true }).focus();
  await page.keyboard.press('ArrowUp');
  expect(await logical(page)).toEqual(beforeTyping);
  expect(await page.evaluate(() => window.chartProbe.mounts)).toBe(mounts);
  expect(errors).toEqual([]);
});

test('levels can be added at distinct prices, edited, removed, validated and restored per session', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors = await setup(page);
  const price = page.getByRole('spinbutton', { name: 'Level price', exact: true });
  const add = page.getByRole('button', { name: 'Add level', exact: true });
  await price.fill('100'); await add.click();
  await price.fill('125.5'); await add.click();
  await expect(page.getByRole('spinbutton', { name: 'Level 1 price', exact: true })).toHaveValue('100');
  await expect(page.getByRole('spinbutton', { name: 'Level 2 price', exact: true })).toHaveValue('125.5');
  await page.getByRole('spinbutton', { name: 'Level 1 price', exact: true }).fill('0');
  await page.getByRole('button', { name: 'Save level 1', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('positive');
  await page.getByRole('spinbutton', { name: 'Level 1 price', exact: true }).fill('110');
  await page.getByRole('button', { name: 'Save level 1', exact: true }).click();
  await price.fill('-2'); await add.click();
  await expect(page.getByRole('alert')).toContainText('positive');
  await expect(page.getByTestId('chart-workspace')).toHaveAttribute('data-drawing-count', '2');
  await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  await settled(page);
  const savedRange = await page.getByTestId('chart-workspace').getAttribute('data-visible-range');
  await page.screenshot({ path: testInfo.outputPath('dark-desktop1440.png'), fullPage: false });
  await page.getByRole('button', { name: 'Light theme' }).click();
  await page.screenshot({ path: testInfo.outputPath('light-desktop1440.png'), fullPage: false });
  await page.getByRole('searchbox').fill('beta');
  await page.getByRole('button', { name: /NSE:BETA/ }).click();
  await expect(page.getByTestId('chart-workspace')).toHaveAttribute('data-drawing-count', '0');
  await page.getByRole('searchbox').fill('infy');
  await page.getByRole('button', { name: /NSE:INFY/ }).click();
  await expect(page.getByRole('spinbutton', { name: 'Level 1 price', exact: true })).toHaveValue('110');
  await expect(page.getByTestId('chart-workspace')).toHaveAttribute('data-visible-range', savedRange!);
  await page.getByRole('button', { name: 'Remove drawing 1', exact: true }).click();
  await expect(page.getByTestId('chart-workspace')).toHaveAttribute('data-drawing-count', '1');
  await page.getByRole('button', { name: 'Clear drawings', exact: true }).click();
  await expect(page.getByTestId('chart-workspace')).toHaveAttribute('data-drawing-count', '0');
  expect(errors).toEqual([]);
});

test('duplicate-price drawing drafts survive deleting an earlier row and saving retains focus', async ({ page }) => {
  await setup(page);
  const price = page.getByRole('spinbutton', { name: 'Level price', exact: true });
  for (const value of ['100', '200', '200']) {
    await price.fill(value);
    await page.getByRole('button', { name: 'Add level', exact: true }).click();
  }
  await page.getByRole('spinbutton', { name: 'Level 2 price', exact: true }).fill('250');
  await page.getByRole('button', { name: 'Remove drawing 1', exact: true }).click();
  await expect(page.getByRole('spinbutton', { name: 'Level 1 price', exact: true })).toHaveValue('250');
  await expect(page.getByRole('spinbutton', { name: 'Level 2 price', exact: true })).toHaveValue('200');
  await page.getByRole('button', { name: 'Save level 2', exact: true }).click();
  const save = page.getByRole('button', { name: 'Save level 1', exact: true });
  await save.focus(); await page.keyboard.press('Enter');
  await expect(save).toBeFocused();
  await page.getByRole('searchbox').fill('beta');
  await page.getByRole('button', { name: /NSE:BETA/ }).click();
  await expect(page.getByTestId('chart-workspace')).toHaveAttribute('data-drawing-count', '0');
  await page.getByRole('searchbox').fill('infy');
  await page.getByRole('button', { name: /NSE:INFY/ }).click();
  await expect(page.getByRole('spinbutton', { name: 'Level 1 price', exact: true })).toHaveValue('250');
  await expect(page.getByRole('spinbutton', { name: 'Level 2 price', exact: true })).toHaveValue('200');
});

for (const theme of ['dark', 'light']) test(`phone390 ${theme} controls, touch and replay preserve usable canvas`, async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const errors = await setup(page);
  if (theme === 'light') await page.getByRole('button', { name: 'Light theme' }).click();
  await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  const chart = page.getByTestId('price-chart'); await chart.scrollIntoViewIfNeeded();
  const box = (await chart.boundingBox())!;
  expect(box.width).toBeGreaterThan(250);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  const before = await logical(page);
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 2 });
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: box.x + 110, y: box.y + 130 }] });
  for (let i = 1; i <= 10; i++) { await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: box.x + 110 + i * 6, y: box.y + 130 }] }); await settled(page); }
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await expect.poll(async () => (await logical(page)).from).not.toBe(before.from);
  expect(await width(page)).toBeCloseTo(before.to - before.from, 5);
  await page.getByRole('button', { name: 'Fit chart', exact: true }).click();
  await settled(page);
  const fullRange = await page.getByTestId('chart-workspace').getAttribute('data-visible-range');
  await page.getByRole('button', { name: 'Replay chart', exact: true }).click();
  await expect(page.getByTestId('bar-count')).toHaveText('120 bars');
  await page.getByRole('slider', { name: 'Replay position' }).fill('1');
  await expect(page.getByTestId('bar-count')).toHaveText('1 bars');
  await page.getByRole('button', { name: 'Exit replay', exact: true }).click();
  await expect(page.getByTestId('bar-count')).toHaveText('180 bars');
  await expect(page.getByTestId('chart-workspace')).toHaveAttribute('data-visible-range', fullRange!);
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({ path: testInfo.outputPath(`${theme}-phone390-controls.png`), fullPage: false });
  await chart.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath(`${theme}-phone390.png`), fullPage: false });
  expect(errors).toEqual([]);
});

test('missing bars disable chart and drawing actions honestly', async ({ page }) => {
  await setup(page);
  await page.route('**/api/bars/**', route => route.fulfill({ json: { status: 'unavailable', bars: [], unavailable_reason: 'Fixture intentionally unavailable.' } }));
  await page.getByRole('button', { name: 'Refresh data', exact: true }).click();
  await expect(page.getByText('Fixture intentionally unavailable.')).toBeVisible();
  for (const name of ['Fit chart', 'Zoom in', 'Zoom out', 'Pan left', 'Pan right', 'Add level']) await expect(page.getByRole('button', { name, exact: true })).toBeDisabled();
});
