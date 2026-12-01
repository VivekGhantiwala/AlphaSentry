import {expect, test} from '@playwright/test';
import {analysis, disclaimer} from '../src/features/intelligence/tests/fixtures';
import {forecast} from '../src/features/predictions/testFixtures';

test('cash profile: select beyond page one, inspect Friday, explicitly request one forecast',async({page,baseURL})=>{
  await page.clock.setFixedTime(new Date('2026-11-29T09:00:00Z'));
  const symbol='NSE:SECOND',record={id:symbol,symbol:'SECOND',exchange:'NSE',kind:'cash',name:'Second synthetic company'};
  const posts:unknown[]=[], unexpected:string[]=[], cutoffs:(string|null)[]=[];
  const snapshot={predictions:[] as typeof forecast[],models:[],outcomes:[],metadata:{} as Record<string,unknown>,running:false,schedule:{enabled:false}};
  await page.context().routeWebSocket(/.*/,ws=>{if(new URL(ws.url()).hostname==='127.0.0.1')ws.connectToServer();else ws.close();});
  await page.route('**/*',route=>{
    const url=new URL(route.request().url()),path=decodeURIComponent(url.pathname);
    if(url.origin!==baseURL){unexpected.push('external');return route.abort();}
    if(!path.startsWith('/api/'))return route.continue();
    const send=(json:unknown,status=200)=>route.fulfill({json,status});
    if(path==='/api/market/status')return send({source_profile:'upstox-research',catalog_count:31,history_configured:true,live_connected:false,catalog_as_of:'2026-11-29'});
    if(path==='/api/instruments')return send(url.searchParams.has('cursor') || url.searchParams.get('exact')==='true'?{items:[record],next_cursor:null}:{items:Array.from({length:30},(_,i)=>({...record,id:`NSE:TEST${i}`,symbol:`TEST${i}`})),next_cursor:'30'});
    if(path.startsWith('/api/bars/'))return send({status:'unavailable',bars:[],unavailable_reason:'Fixture chart has no history.'});
    if(path.startsWith('/api/research/'))return send({status:'unavailable',data_mode:'historical',as_of:'2026-11-27',assumptions:[],prediction:null});
    if(path==='/api/cash/study/'+symbol){cutoffs.push(url.searchParams.get('as_of'));return send({symbol,as_of:url.searchParams.get('as_of'),last_session:'2026-11-27',source:'Synthetic adapter',price_adjustment:'Provider OHLC; adjustment unverified',basis:'provider_reported',bars:analysis.bars,indicators:analysis.indicators,indicator_notes:{},adjusted_analysis:null,notes:[],why:{intraday_pct:1,move_pct:null,note:'No aligned benchmark.',catalysts:'News and filings not checked; no cause established.'},disclaimer});}
    if(path==='/api/cash/movers')return send({detail:'A dated closing snapshot is required.'},503);
    if(path==='/api/predictions' && url.searchParams.get('symbol')===symbol)return send(snapshot);
    if(path==='/api/predictions/refresh'){
      posts.push(route.request().postDataJSON());snapshot.predictions=[{...forecast,symbol}];snapshot.metadata={cash:{status:'ready',as_of:forecast.as_of,model_id:forecast.model_id,requested_count:1,covered_count:1}};return send(snapshot);
    }
    unexpected.push(path);return send({detail:'Unconfigured fixture'},503);
  });
  await page.goto('/');await page.getByRole('button',{name:'Load more instruments'}).click();await page.getByRole('button',{name:`${symbol} ${record.name}`}).click();
  await page.getByRole('button',{name:'Technical analysis',exact:true}).click();await expect(page.getByRole('heading',{name:record.name})).toBeVisible();await expect(page.getByRole('region',{name:'Cash daily study'}).getByText('2026-11-27',{exact:true})).toBeVisible();
  await expect(page.getByText('Provider-reported daily history')).toBeVisible();const desk=page.getByRole('region',{name:'Cash price chart'});await expect(desk).toBeVisible();
  await desk.getByRole('button',{name:'20 sessions'}).click();await desk.getByRole('button',{name:'Close line'}).click();
  const inspector=desk.getByRole('group',{name:'Inspect candle'});await inspector.focus();await inspector.press('ArrowLeft');
  await expect(desk.getByLabel('Inspected close')).toHaveText('99.5');
  await desk.getByRole('button',{name:'Expand chart'}).click();await desk.getByRole('button',{name:'Restore chart'}).click();
  await expect(page.getByRole('heading',{name:/Technical Score/})).toHaveCount(0);
  await page.getByRole('button',{name:'Show technical panes'}).click();await page.getByText('Daily data table',{exact:true}).click();
  await page.getByLabel('Indicator columns').selectOption('trend');const table=page.getByRole('table',{name:'Provider-reported daily data and server indicators'});
  await expect(table.getByRole('columnheader',{name:'sma_50'})).toBeVisible();await expect(table.getByRole('columnheader',{name:'rsi_14'})).toHaveCount(0);
  await page.getByRole('button',{name:'Hide technical panes'}).click();
  await page.getByRole('button',{name:'Market Movers',exact:true}).click();await expect(page.getByRole('alert')).toContainText('snapshot');
  await page.getByRole('button',{name:'Stock Analysis',exact:true}).click();await expect(page.getByText('Provider-reported daily history')).toBeVisible();
  await page.getByRole('button',{name:'Prediction',exact:true}).click();await expect(page.getByText('No research run yet')).toBeVisible();expect(posts).toEqual([]);
  await page.getByRole('button',{name:`Run research for ${symbol}`}).click();await expect(page.getByText('62.5%',{exact:true})).toBeVisible();expect(posts).toEqual([{kind:'cash',symbols:[symbol],horizon_sessions:1,as_of:'2026-11-29'}]);
  await page.getByRole('button',{name:'Inspect stock'}).click();await page.getByRole('button',{name:'Open completed-session study'}).click();
  await expect(page.getByText('Provider-reported daily history')).toBeVisible();expect(cutoffs.at(-1)).toBe(forecast.as_of);
  await page.getByRole('button',{name:'Open chart',exact:true}).click();await expect(page.getByTestId('chart-cutoff')).toHaveText(forecast.as_of);
  await page.getByRole('button',{name:'Prediction',exact:true}).click();await page.getByRole('button',{name:'Forecasts',exact:true}).click();await expect(page.getByText('62.5%',{exact:true})).toBeVisible();
  let resume!:()=>void, started!:()=>void, finished!:()=>void;
  const pending=new Promise<void>(r=>{resume=r;}),start=new Promise<void>(r=>{started=r;}),finish=new Promise<void>(r=>{finished=r;});
  await page.route('**/api/instruments?**',async route=>{const u=new URL(route.request().url());if(u.searchParams.get('query')!==symbol || u.searchParams.get('exact')!=='true')return route.fallback();started();await pending;try{await route.fulfill({json:{items:[record],next_cursor:null}});}finally{finished();}});
  await page.getByRole('button',{name:'Open chart',exact:true}).click();await start;await page.getByRole('link',{name:'Signal Room',exact:true}).click();
  await page.getByRole('button',{name:/^NSE:TEST0 /}).click();resume();await finish;
  await page.evaluate(()=>new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
  await expect(page.getByRole('heading',{name:'TEST0',exact:true})).toBeVisible();expect(unexpected).toEqual([]);
});


test('a demo entry without synthetic identity cannot request operator data',async({page,baseURL})=>{
  const calls:string[]=[];
  await page.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin!==baseURL)return route.abort();if(u.pathname==='/__demo_api/identity')return route.fulfill({status:404,json:{detail:'Not a demo'}});if(u.pathname.startsWith('/api/')){calls.push(u.pathname);return route.fulfill({status:503,json:{detail:'Wrong service'}});}return route.continue();});
  await page.goto('/demo.html');await expect(page.getByRole('alert')).toContainText('Synthetic demo backend not connected');expect(calls).toEqual([]);
});
