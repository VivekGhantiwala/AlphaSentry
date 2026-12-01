import { chromium, expect } from '../frontend/node_modules/@playwright/test/index.mjs';
import { createHash } from 'node:crypto';
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import path from 'node:path';

const url = process.argv[2] ?? 'http://127.0.0.1:4175/demo.html';
const output = path.resolve(process.argv[3] ?? '../docs/assets/demo');
const frames = path.resolve(process.argv[4] ?? '../build/media-frames');
const label = 'DEMO DATA · SYNTHETIC';
const captures = [];
const externalRequests = [];

await mkdir(output, { recursive: true });
await mkdir(frames, { recursive: true });
const browser = await chromium.launch({ headless: true });

async function installOfflineGuard(context) {
  await context.route('**/*', async route => {
    const host = new URL(route.request().url()).hostname;
    if (!host || ['127.0.0.1', 'localhost'].includes(host)) await route.continue();
    else {
      externalRequests.push(route.request().url());
      await route.abort();
    }
  });
  await context.routeWebSocket(/.*/, async socket => {
    const host = new URL(socket.url()).hostname;
    if (['127.0.0.1', 'localhost'].includes(host)) socket.connectToServer();
    else {
      externalRequests.push(socket.url());
      await socket.close({ code: 1008, reason: 'Offline capture' });
    }
  });
}

async function labelEvidence(target) {
  const locator = target.getByText(label, { exact: true }).first();
  await expect(locator).toBeVisible();
  await expect(locator).toBeInViewport();
  const box = await locator.boundingBox();
  const viewport = target.viewportSize();
  if (!box || !viewport || box.x < 0 || box.y < 0 || box.x + box.width > viewport.width || box.y + box.height > viewport.height) {
    throw new Error('Synthetic-data label is not fully inside the capture viewport.');
  }
  const proof = await locator.screenshot({ animations: 'disabled' });
  return {
    label_box: {
      x: Math.floor(box.x),
      y: Math.floor(box.y),
      width: Math.ceil(box.width),
      height: Math.ceil(box.height),
    },
    label_proof_png: proof.toString('base64'),
  };
}

async function chartReady(target) {
  await expect(target.getByTestId('bar-count')).toHaveText('180 bars');
  await expect(target.locator('#chart-panel canvas').first()).toBeVisible();
  return { bar_count: '180 bars', chart_visible: true };
}

async function predictionReady(target) {
  const forecasts = target.getByText('Chance of positive after-cost return');
  await expect(forecasts).toHaveCount(3);
  await expect(forecasts.first()).toBeVisible();
  return { forecast_count: 3, forecast_visible: true };
}

async function capture(target, name, kind, loadedState) {
  const evidence = await labelEvidence(target);
  const destination = path.join(output, name);
  await target.screenshot({ path: destination, animations: 'disabled' });
  captures.push({
    file: name,
    kind,
    label,
    loaded_state: loadedState,
    ...evidence,
    sha256: createHash('sha256').update(await readFile(destination)).digest('hex'),
  });
}

let animationCapture;
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  await installOfflineGuard(context);
  const page = await context.newPage();
  await page.goto(url);
  await capture(page, 'signal-room.png', 'screenshot', await chartReady(page));

  await page.getByRole('button', { name: 'Prediction', exact: true }).click();
  await capture(page, 'prediction.png', 'screenshot', await predictionReady(page));

  await page.getByRole('link', { name: 'Signal Room', exact: true }).click();
  await chartReady(page);
  await page.locator('summary').filter({ hasText: 'Hypothetical option calculator' }).click();
  const optionTable = page.getByRole('table', { name: 'Model option chain' });
  await optionTable.scrollIntoViewIfNeeded();
  await expect(optionTable).toBeVisible();
  await capture(page, 'options-lab.png', 'screenshot', { option_table_visible: true });
  await context.close();

  const socialContext = await browser.newContext({ viewport: { width: 1280, height: 640 }, deviceScaleFactor: 1 });
  await installOfflineGuard(socialContext);
  const social = await socialContext.newPage();
  await social.goto(url);
  await capture(social, 'social-preview.png', 'social-preview', await chartReady(social));
  await socialContext.close();

  const mobileContext = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
  await installOfflineGuard(mobileContext);
  const mobile = await mobileContext.newPage();
  await mobile.goto(url);
  await capture(mobile, 'mobile-signal-room.png', 'screenshot', await chartReady(mobile));
  await mobileContext.close();

  const gifContext = await browser.newContext({ viewport: { width: 960, height: 540 }, deviceScaleFactor: 1 });
  await installOfflineGuard(gifContext);
  const gifPage = await gifContext.newPage();
  await gifPage.goto(url);
  const animationLabel = await labelEvidence(gifPage);
  const states = { chart: await chartReady(gifPage), prediction: undefined, options: undefined };
  for (let frame = 0; frame < 90; frame += 1) {
    if (frame === 25) {
      await gifPage.getByRole('button', { name: 'Prediction', exact: true }).click();
      states.prediction = await predictionReady(gifPage);
    }
    if (frame === 55) {
      await gifPage.getByRole('link', { name: 'Signal Room', exact: true }).click();
      await chartReady(gifPage);
      await gifPage.locator('summary').filter({ hasText: 'Hypothetical option calculator' }).click();
      const table = gifPage.getByRole('table', { name: 'Model option chain' });
      await table.scrollIntoViewIfNeeded();
      await expect(table).toBeVisible();
      states.options = { option_table_visible: true };
    }
    const badge = gifPage.getByText(label, { exact: true }).first();
    await expect(badge).toBeVisible();
    await expect(badge).toBeInViewport();
    await gifPage.screenshot({ path: path.join(frames, `frame-${String(frame).padStart(3, '0')}.png`), animations: 'disabled' });
  }
  animationCapture = { label, loaded_states: states, ...animationLabel };
  await gifContext.close();
} finally {
  await browser.close();
}

if (externalRequests.length) throw new Error(`External requests blocked during capture: ${externalRequests.join(', ')}`);
const expectedPngs = new Set(captures.map(item => item.file));
const stale = (await readdir(output)).filter(file => file.endsWith('.png') && !expectedPngs.has(file));
if (stale.length) throw new Error(`Unexpected stale PNG files: ${stale.join(', ')}`);
await writeFile(
  path.join(output, 'capture-manifest.json'),
  `${JSON.stringify({ source: 'host-only offline demo', data_mode: 'synthetic', label, screenshots: captures, animation_capture: animationCapture }, null, 2)}\n`,
);
console.log(JSON.stringify({ output, frames, screenshot_count: captures.filter(item => item.kind === 'screenshot').length }, null, 2));
