import type { Page } from '@playwright/test';
import { syntheticBars } from '../src/domain/synthetic';
import type { InstrumentId } from '../src/domain/market';

// Test-only fixtures travel through the real API boundary. Production never imports this module.
export async function stubHistoricalBars(page: Page) {
  await page.route('**/api/bars/**', route => {
    const url=new URL(route.request().url());
    const symbol=decodeURIComponent(url.pathname.split('/').at(-1)!) as InstrumentId;
    const asOf=url.searchParams.get('as_of') || '2026-10-30';
    const bars=syntheticBars(symbol,'1D',180,asOf);
    return route.fulfill({json:{status:bars.length?'available':'unavailable',data_mode:'historical',symbol,as_of:asOf,
      last_session:bars.length?new Date(bars.at(-1)!.time*1000).toISOString().slice(0,10):null,bars,
      source:'Deterministic test fixture only',licence_notes:'Tests only',price_adjustment:'Fixture',sha256:'a'.repeat(64),
      warnings:[],unavailable_reason:bars.length?null:'No fixture for invalid cutoff.'}});
  });
  await page.route('**/api/predictions',r=>r.fulfill({json:{predictions:[],outcomes:[],models:[],metadata:{},running:false}}));
}
