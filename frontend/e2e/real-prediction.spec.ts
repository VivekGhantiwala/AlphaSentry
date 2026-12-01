import { expect, test } from '@playwright/test';
import { forecast, context } from '../src/features/predictions/testFixtures';
const empty = { predictions:[], outcomes:[], models:[], metadata:{}, running:false };
test.beforeEach(async({page})=>{
  await page.route('**/api/market/status',r=>r.fulfill({json:{catalog_count:1,counts:{cash:1},catalog_as_of:'2026-11-03',history_configured:true,live_connected:false}}));
  await page.route('**/api/instruments?**',r=>r.fulfill({json:{items:[{id:'NSE:INFY',exchange:'NSE',symbol:'INFY',name:'Infosys',kind:'cash'}],next_cursor:null}}));
  await page.route('**/api/research/**',r=>r.fulfill({json:{data_mode:'historical',as_of:'2026-11-03',dataset_id:null,experiment_id:null,model_id:null,score_semantics:'Research only',assumptions:[],unavailable_reason:'No experiment',status:'unavailable',symbol:'NSE:INFY',prediction:null}}));
  await page.route('**/api/bars/**',r=>r.fulfill({json:{status:'available',data_mode:'historical',symbol:'NSE:INFY',as_of:'2026-11-04',last_session:'2026-11-03',bars:[{time:1793664000,open:120,high:125,low:119,close:121.25,volume:1000}],source:'Recorded provider fixture',licence_notes:'test',price_adjustment:'test',sha256:'a'.repeat(64),warnings:[],unavailable_reason:null}}));
  await page.route('**/api/predictions',r=>r.fulfill({json:empty}));
  await page.route('**/api/predictions/refresh',r=>r.fulfill({json:{...empty,
    predictions:[{id:'p1',symbol:'NSE:INFY',kind:'cash',as_of:'2026-11-03',issued_at:'2026-11-04T08:00:00Z',model_id:'m1',probability:.625,cost_bps:20,source_hash:'h',calendar_id:'c1',target_session:null,status:'research_only',calendar_verified:false,evidence:[]}],
    metadata:{cash:{status:'ready',as_of:'2026-11-03',model_id:'m1',covered_count:1,requested_count:1,gainers:[],errors:[]}}
  }}));
  await page.goto('/');
});

test('production starts on actual API history without a synthetic control or fallback',async({page})=>{
  await expect(page.getByTestId('selected-quote')).toHaveText('121.25');
  await expect(page.getByRole('button',{name:'Synthetic mode'})).toHaveCount(0);
  await expect(page.getByText('SYNTHETIC DEMO',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'5m',exact:true})).toBeDisabled();
});

test('Prediction tab exposes all asset classes and exact saved forecasts without remounting chart',async({page})=>{
  const chart=await page.getByTestId('price-chart').elementHandle();
  await page.getByRole('button',{name:'Prediction',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Prediction',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Refresh research',exact:true}).click();
  await expect(page.getByText('62.5%')).toBeVisible();
  await page.getByRole('button',{name:'History',exact:true}).click();
  await expect(page.getByText('Pending outcome')).toBeVisible();
  await page.getByRole('button',{name:'Options',exact:true}).click();
  await expect(page.getByText(/Actual contract history required/)).toBeVisible();
  await page.getByRole('button',{name:'Futures',exact:true}).click();
  await expect(page.getByText('62.5%')).toHaveCount(0);
  await page.getByRole('link',{name:'Signal Room',exact:true}).click();
  await expect(page.getByTestId('selected-quote')).toHaveText('121.25');
  expect(await chart!.evaluate(el=>el.isConnected)).toBe(true);
});

test('provider failure blanks the quote instead of generating prices',async({page})=>{
  await page.route('**/api/bars/**',r=>r.fulfill({status:503,json:{detail:'Provider unavailable'}}));
  await page.getByRole('button',{name:'Refresh data',exact:true}).click();
  await expect(page.getByTestId('selected-quote')).toHaveText('—');
  await expect(page.getByText(/Historical API unavailable/)).toBeVisible();
});

test('phone exposes a forecast before the first viewport ends',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.getByRole('button',{name:'Prediction',exact:true}).click();
  await page.getByRole('button',{name:'Refresh research',exact:true}).click();
  const probability=page.locator('.forecast-probability').first();
  await expect(probability).toBeVisible();
  expect((await probability.boundingBox())!.y).toBeLessThan(750);
});

test('horizons keep frozen risk plans separate and preserve beginner/pro truth',async({page})=>{
  const week={...forecast,id:'b'.repeat(32),model_id:'m5',horizon_sessions:5,probability:.75,
    risk_plan:{...forecast.risk_plan!,horizon_sessions:5,atr_multiplier:2,risk_per_unit:8,stop_loss:92,targets:[108,116,124]}};
  const month={...forecast,id:'c'.repeat(32),model_id:'m21',horizon_sessions:21,probability:.55,
    risk_plan:{...forecast.risk_plan!,horizon_sessions:21,atr_multiplier:3,risk_per_unit:12,stop_loss:88,targets:[112,124,136]}};
  await page.route('**/api/predictions',r=>r.fulfill({json:{...empty,
    predictions:[{...forecast,evidence:[{feature:'return_20',value:.125,contribution:.1}]},week,month],
    metadata:{cash:{status:'ready',as_of:forecast.as_of,model_id:'m1'},
      'cash:5':{status:'ready',as_of:forecast.as_of,model_id:'m5'},
      'cash:21':{status:'ready',as_of:forecast.as_of,model_id:'m21'}}}}));
  const chart=await page.getByTestId('price-chart').elementHandle();
  await page.getByRole('button',{name:'Prediction',exact:true}).click();
  await expect(page.getByRole('button',{name:'Beginner',exact:true})).toHaveAttribute('aria-pressed','true');
  await expect(page.getByText('62.5%',{exact:true})).toBeVisible();
  for(const value of ['₹100.00','₹94.00','₹106.00','₹112.00','₹118.00'])
    await expect(page.locator('.risk-levels').getByText(value,{exact:true})).toBeVisible();
  await expect(page.getByText('20-session price change',{exact:true})).toBeVisible();
  await expect(page.getByText('12.5%',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Professional',exact:true}).click();
  await expect(page.getByText('return_20',{exact:true})).toBeVisible();
  await expect(page.getByText('62.5%',{exact:true})).toBeVisible();
  await expect(page.getByText('12.5%',{exact:true})).toHaveCount(0);
  const weekButton=page.getByRole('button',{name:/1 week/});
  await weekButton.focus();
  await page.keyboard.press('Enter');
  await expect(weekButton).toBeFocused();
  await expect(weekButton).toHaveAttribute('aria-pressed','true');
  await expect(page.getByText('75.0%',{exact:true})).toBeVisible();
  await expect(page.getByText('62.5%',{exact:true})).toHaveCount(0);
  await expect(page.locator('.risk-levels').getByText('₹92.00',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:/1 month/}).click();
  await expect(page.getByText('55.0%',{exact:true})).toBeVisible();
  await expect(page.getByText('75.0%',{exact:true})).toHaveCount(0);
  await expect(page.locator('.risk-levels').getByText('₹88.00',{exact:true})).toBeVisible();
  await expect(page.getByText(/Targets are scenarios/)).toBeVisible();
  await page.getByRole('link',{name:'Signal Room',exact:true}).click();
  expect(await chart!.evaluate(el=>el.isConnected)).toBe(true);
});

test('stock investigation preserves currency and cutoff then clears failed source data',async({page})=>{
  await page.route('**/api/predictions',r=>r.fulfill({json:{...empty,predictions:[forecast],
    metadata:{cash:{status:'ready',as_of:forecast.as_of,model_id:forecast.model_id}}}}));
  await page.route('**/api/stocks/**/context?**',async r=>{
    const url=new URL(r.request().url());
    expect(decodeURIComponent(url.pathname)).toBe('/api/stocks/NSE:INFY/context');
    expect(url.searchParams.get('as_of')).toBe('2026-11-12');
    await r.fulfill({json:context});
  });
  await page.getByRole('button',{name:'Prediction',exact:true}).click();
  await page.getByRole('button',{name:'Inspect stock',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Infosys Limited',exact:true})).toBeVisible();
  await expect(page.getByRole('table',{name:'Observed company fundamentals'})).toContainText('20B USD');
  await expect(page.getByText(/These figures are not historical model inputs/)).toBeVisible();
  const headline=page.getByRole('link',{name:context.news.items![0].title});
  await expect(headline).toHaveAttribute('href',context.news.items![0].url);
  await expect(headline).toHaveAttribute('rel','noopener noreferrer');
  await page.route('**/api/stocks/**/context?**',r=>r.fulfill({status:503,json:{detail:'Provider unavailable'}}));
  await page.getByRole('button',{name:'Reload stock check',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('Provider unavailable');
  await expect(page.getByRole('table',{name:'Observed company fundamentals'})).toHaveCount(0);
  await expect(headline).toHaveCount(0);
});

test('example sizing sends only chosen forecast and supplied hypothetical inputs',async({page})=>{
  await page.route('**/api/predictions',r=>r.fulfill({json:{...empty,predictions:[forecast],
    metadata:{cash:{status:'ready',as_of:forecast.as_of,model_id:forecast.model_id}}}}));
  await page.route('**/api/predictions/size',async r=>{
    expect(r.request().postDataJSON()).toEqual({forecast_id:'a'.repeat(32),capital:1000,risk_percent:1});
    await r.fulfill({json:{quantity:1,risk_budget:10,modeled_loss:6.2,reference_notional:100,
      estimated_total_cost:.2,capital:1000,risk_percent:1,warning:'Gaps can exceed modeled loss.'}});
  });
  await page.getByRole('button',{name:'Prediction',exact:true}).click();
  await page.getByText('Example sizing',{exact:true}).click();
  await page.getByLabel('Example capital (₹)',{exact:true}).fill('1000');
  await page.getByRole('button',{name:'Estimate size',exact:true}).click();
  await expect(page.getByRole('status')).toContainText('1 share');
  await expect(page.getByRole('status')).toContainText('Gaps can exceed modeled loss.');
});
