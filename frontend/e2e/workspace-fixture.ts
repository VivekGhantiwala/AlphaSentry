import { expect, test, type Page } from '@playwright/test';
import { instrument, analysis, why } from '../src/features/intelligence/tests/fixtures';
import { chain, payoff, provenance } from '../src/test/options-fixture';
import { stubHistoricalBars } from './history-fixture';

export async function openFixture(page: Page, path = '/demo.html') {
  const origin = test.info().project.use.baseURL!;
  await page.clock.setFixedTime(new Date('2026-10-30T12:00:00Z'));
  await page.context().routeWebSocket(/.*/, socket => {
    if (new URL(socket.url()).origin === origin.replace('http:', 'ws:')) socket.connectToServer();
    else socket.close();
  });
  await page.context().route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if(url.pathname==='/__demo_api/identity')return route.fulfill({json:{profile:'synthetic-demo',run_id:'1'.repeat(32)}});
    url.pathname=url.pathname.replace(/^\/__demo_api\/[0-9a-f]{32}\/api\//,'/api/');
    if (!url.pathname.startsWith('/api/')) return route.continue();
    const send = (json: unknown) => route.fulfill({ json });
    if (url.pathname === '/api/instruments') return send({items: [instrument], next_cursor: null});
    if (url.pathname === '/api/market/status') return send({catalog_count: 1, catalog_as_of: '2026-09-30'});
    if (url.pathname.startsWith('/api/research/')) return send({...provenance, status: 'unavailable', prediction: null, unavailable_reason: 'Synthetic fixture: no saved experiment.'});
    if (url.pathname === '/api/options/chain') return send(chain);
    if (url.pathname === '/api/options/payoff') return send(payoff);
    if (decodeURIComponent(url.pathname) === '/api/analysis/NSE:ALPHA') return send(analysis);
    if (decodeURIComponent(url.pathname) === '/api/analysis/NSE:ALPHA/why') return send(why);
    return route.fulfill({status: 503, json: {error: {message: 'No local fixture'}}});
  });
  await stubHistoricalBars(page);
  await page.goto(path);
  await expect(page.getByTestId('bar-count')).toHaveText('180 bars');
  await expect(page.getByTestId('catalog-count')).toHaveText('1 instruments');
  await expect(page.locator('.instrument-results')).toHaveAttribute('aria-busy', 'false');
}
