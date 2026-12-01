import { expect, test, type Locator, type Page } from '@playwright/test';
import { analysis } from '../src/features/intelligence/tests/fixtures';
import { openFixture } from './workspace-fixture';

// Inventory independently of successful Tab stops. A native button with tabindex=-1
// is still expected; disabled or collapsed controls are not interactive.
const interactive = ':is(a[href], button, input, select, textarea, summary, [role=button], [role=tab], [contenteditable=true], [tabindex="0"]):not(:disabled)';

async function assertTabCycle(page: Page, scope: Locator, workflow: string) {
  const controls = scope.locator(interactive).filter({visible: true});
  const names = await controls.evaluateAll(nodes => nodes.map(el => el.getAttribute('aria-label') || el.id || el.textContent?.trim() || el.tagName));
  expect(names.length).toBeGreaterThan(2);
  const seen: number[] = [];
  for (let step = 0; step < 240 && seen.length < names.length; step++) {
    await page.keyboard.press('Tab');
    const hit = await controls.evaluateAll(nodes => {
      const el = document.activeElement;
      if (!el) return null;
      const index = nodes.indexOf(el as HTMLElement);
      if (index < 0) return null;
      const visibleRing = [el, el.closest('label')].some(node => {
        if (!node) return false;
        const style = getComputedStyle(node);
        return !['none','hidden'].includes(style.outlineStyle) && parseFloat(style.outlineWidth) >= 1 &&
          !['transparent','rgba(0, 0, 0, 0)'].includes(style.outlineColor);
      });
      return {index, visibleRing};
    });
    if (!hit || seen.at(-1) === hit.index) continue; // date subfields share one focus owner
    expect(hit.visibleRing, `focus ring: ${names[hit.index]}`).toBe(true);
    if (seen.includes(hit.index)) break;
    seen.push(hit.index);
  }
  expect(names.filter((_, i) => !seen.includes(i)), 'unreachable controls').toEqual([]);
  expect(seen).toEqual(names.map((_, i) => (seen[0] + i) % names.length));
  console.log(`${workflow}: ${seen.length}/${names.length} controls in Tab order with visible focus`);
}

async function tabTo(page: Page, target: Locator) {
  await expect(target).toBeVisible();
  for (let step = 0; step < 140; step++) {
    await page.keyboard.press('Tab');
    if (await target.evaluate(el => el === document.activeElement)) return;
  }
  await expect(target).toBeFocused();
}

test('phone discovery: Tab reaches filters, watchlist and results', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await openFixture(page);
  await tabTo(page, page.getByRole('button', {name:'Find instruments'}));
  await page.keyboard.press('Enter');
  await expect(page.getByRole('searchbox')).toBeFocused();
  await assertTabCycle(page, page.locator('#discovery-panel'), 'Discovery');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', {name:'Find instruments'})).toBeFocused();
});

test('chart: Tab reaches navigation, drawing editors and replay', async ({page}) => {
  await openFixture(page);
  await tabTo(page, page.getByRole('button', {name:'Add level',exact:true}));
  await page.keyboard.press('Enter');
  await expect(page.getByRole('button', {name:'Save level 1'})).toBeVisible();
  await tabTo(page, page.getByRole('button', {name:'Replay chart'}));
  await page.keyboard.press('Enter');
  await expect(page.getByRole('slider', {name:'Replay position'})).toBeVisible();
  await assertTabCycle(page, page.locator('#chart-panel'), 'Chart and replay');
});

test('options: Tab reaches assumptions, contracts and editable strategy', async ({page}) => {
  await openFixture(page);
  await tabTo(page, page.getByText('Hypothetical option calculator', {exact:true}));
  await page.keyboard.press('Enter');
  await tabTo(page, page.getByRole('button', {name:'Add CE 100'}));
  await page.keyboard.press('Enter');
  await expect(page.getByRole('table', {name:'Expiry payoff data'})).toBeVisible();
  await assertTabCycle(page, page.locator('#options-panel'), 'Options');
});

test('reduced motion removes active pointer scale and transition time', async ({page}) => {
  await openFixture(page);
  const button = page.getByRole('button', {name:'Light theme'});
  const measurement = async () => {
    await button.hover(); await page.mouse.down();
    try { return await button.evaluate(el => ({transform: getComputedStyle(el).transform, duration: getComputedStyle(el).transitionDuration})); }
    finally { await page.mouse.move(0,0); await page.mouse.up(); }
  };
  await page.emulateMedia({reducedMotion:'no-preference'});
  const normal = await measurement();
  expect(normal.transform).not.toBe('none');
  expect(normal.duration.split(',').some(value => parseFloat(value) > 0)).toBe(true);
  await page.emulateMedia({reducedMotion:'reduce'});
  const reduced = await measurement();
  expect(reduced.transform).toBe('none');
  expect(reduced.duration.split(',').every(value => parseFloat(value) === 0)).toBe(true);
  console.log('Pointer active:', JSON.stringify({normal, reduced}));
});

const day = (time:number) => new Date(time*1000).toISOString().slice(0,10);
test('price graphic announces instrument and current date range after zoom', async ({page}) => {
  await openFixture(page);
  const workspace = page.getByTestId('chart-workspace');
  const image = workspace.getByRole('img', {name: /^NSE:ALPHA price chart, /});
  const checkLabel = async () => {
    await expect(image).toBeVisible();
    // Compare in one DOM read: initial fit and zoom can publish successive native ranges.
    await expect.poll(() => workspace.evaluate(el => {
      const bounds = el.getAttribute('data-visible-range')?.split(':').map(Number);
      if (!bounds || bounds.length !== 2) return false;
      const interval = bounds.map(t => new Date(t * 1000).toISOString().slice(0, 10)).join(' to ');
      return el.querySelector('canvas[role="img"]')?.getAttribute('aria-label') === `NSE:ALPHA price chart, ${interval}`;
    })).toBe(true);
  };
  await page.getByRole('button', {name:'Fit chart',exact:true}).click();
  await checkLabel();
  const before = await workspace.getAttribute('data-visible-range');
  await page.getByRole('button', {name:'Zoom in',exact:true}).click();
  await expect(workspace).not.toHaveAttribute('data-visible-range', before!);
  await checkLabel();
});

test('payoff graphic announces underlying and plotted price interval', async ({page}) => {
  await openFixture(page);
  await page.getByText('Hypothetical option calculator', {exact:true}).click();
  await page.getByRole('button', {name:'Add CE 100'}).click();
  await expect(page.getByRole('img', {name:'NSE:ALPHA expiry payoff, underlying price 80 to 120; exact values in table below'})).toBeVisible();
});

test('all five analysis plots announce instrument and loaded date interval', async ({page}) => {
  await openFixture(page, '/');
  await page.getByRole('button', {name:'NSE:ALPHA ALPHA SYNTHETIC FIXTURE'}).click();
  await page.getByRole('button', {name:'Technical analysis',exact:true}).click();
  await expect(page.getByRole('heading', {name:'Targets',exact:true})).toBeVisible();
  const interval = `${day(analysis.bars[0].time)} to ${day(analysis.bars.at(-1)!.time)}`;
  for (const pane of ['Candles / INR','RSI 14 / index','MACD / INR','Volume / shares','OBV / signed shares']) {
    await expect(page.getByRole('img', {name:`NSE:ALPHA ${pane}, loaded sessions ${interval}`,exact:true})).toBeVisible();
  }
});
