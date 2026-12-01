import { fileURLToPath } from 'node:url';
import { expect, test, type Page, type BrowserContext } from '@playwright/test';
import { analysis, cautious, disclaimer, instrument, movers, rejected, summary, why } from '../src/features/intelligence/tests/fixtures';
import { forecast } from '../src/features/predictions/testFixtures';

// All data in this browser run is synthetic. No backend or provider process is used.
async function fixtures(page:Page,context:BrowserContext) {
  const state={offline:false,whyError:false,unknown:false,delayAlpha:false,analysisOverride:undefined as typeof analysis|undefined};
  const errors:string[]=[];const external:string[]=[];const calls:string[]=[];
  page.on('pageerror',error=>errors.push(error.message));
  page.on('console',message=>{if(message.type()==='error')errors.push(message.text());});
  const catalog=[instrument,{...instrument,id:'NSE:BETA',symbol:'BETA',name:'BETA REJECTED SYNTHETIC FIXTURE'},{...instrument,id:'NSE:GAMMA',symbol:'GAMMA',name:'GAMMA CAUTIOUS SYNTHETIC FIXTURE'}];
  let release: (()=>void)|undefined;
  await context.routeWebSocket(/.*/,route=>{const u=new URL(route.url());if(['127.0.0.1','localhost','[::1]'].includes(u.hostname))route.connectToServer();else{external.push(route.url());route.close();}});
  await context.route('**/*',async route=>{
    const url=new URL(route.request().url());
    if(!['127.0.0.1','localhost','[::1]'].includes(url.hostname)){external.push(url.href);await route.abort('blockedbyclient');return;}
    if(!url.pathname.startsWith('/api/')){await route.continue();return;}
    calls.push(url.pathname);
    const send=(body:unknown,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
    if(url.pathname==='/api/market/status')return send({catalog_count:3,counts:{cash:3,index:0,option:0,future:0},catalog_as_of:'2026-11-24',history_configured:false,live_connected:false});
    if(url.pathname.startsWith('/api/research/'))return send({status:'unavailable',data_mode:'historical',symbol:'NSE:INFY',as_of:'2026-11-24',assumptions:[],unavailable_reason:'SYNTHETIC BROWSER / no saved experiment'});
    if(url.pathname.startsWith('/api/bars/'))return send({status:'unavailable',bars:[],unavailable_reason:'SYNTHETIC BROWSER / legacy history not connected'});
    if(url.pathname==='/api/instruments'){
      if(state.delayAlpha && url.searchParams.get('query')==='NSE:ALPHA')await new Promise<void>(resolve=>{release=resolve;});
      try{return await send({items:state.unknown?[]:catalog,total:3});}catch{return;}
    }
    if(state.offline)return send({error:{code:'fixture_unavailable',message:'Provider not connected (synthetic offline fixture)'},disclaimer},503);
    if(url.pathname==='/api/market/summary')return send(summary);
    if(url.pathname==='/api/market/gainers')return send({...movers,items:[...movers.items,{...movers.items[0],symbol:'NSE:GAMMA',change_pct:1.2}]});
    if(url.pathname==='/api/market/losers')return send({...movers,items:[{...movers.items[0],symbol:'NSE:BETA',change_pct:-4}]});
    if(url.pathname==='/api/predictions')return send({predictions:[{...forecast,symbol:instrument.id}],outcomes:[],models:[],metadata:{cash:{status:'ready',as_of:forecast.as_of,model_id:'m1'}},schedule:{enabled:false},running:false});
    if(url.pathname.startsWith('/api/analysis/')){
      const symbol=decodeURIComponent(url.pathname.split('/')[3]);
      if(url.pathname.endsWith('/why'))return state.whyError?send({error:{code:'why_unavailable',message:'Explanation unavailable (synthetic fixture)'}},503):send({...why,symbol});
      const value=state.analysisOverride ?? (symbol==='NSE:BETA'?rejected:symbol==='NSE:GAMMA'?cautious:analysis);
      return send({...value,symbol,name:catalog.find(row=>row.id===symbol)?.name ?? instrument.name});
    }
    errors.push(`Unexpected API route ${url.pathname}`);return send({error:{code:'unexpected_fixture_route',message:'Unavailable'}},503);
  });
  await page.addInitScript(()=>document.addEventListener('DOMContentLoaded',()=>{
    const banner=document.createElement('div');banner.id='fixture-run-label';banner.textContent='FIXTURE-BACKED BROWSER RUN / SYNTHETIC / NO PROVIDERS';
    banner.style.cssText='padding:8px 16px;background:#111;color:#fff;font:12px sans-serif;text-align:center;position:relative;z-index:50';document.body.prepend(banner);
  }));
  return {state,errors,external,calls,release:()=>release?.()};
}
async function noOverflow(page:Page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);}

test('internal-null native canvas strokes never bridge the missing RSI session',async({page,context})=>{
  // Observe actual installed-library Canvas2D stroke paths, not a series mock or table inference.
  await page.addInitScript(()=>{
    const probe=window as unknown as {rsiStrokes:number[][][]};probe.rsiStrokes=[];
    const paths=new WeakMap<CanvasRenderingContext2D,number[][]>();
    const proto=CanvasRenderingContext2D.prototype;
    const begin=proto.beginPath,move=proto.moveTo,line=proto.lineTo,stroke=proto.stroke;
    proto.beginPath=function(){paths.set(this,[]);return begin.call(this);};
    proto.moveTo=function(x,y){paths.set(this,[[x,y]]);return move.call(this,x,y);};
    proto.lineTo=function(x,y){paths.get(this)?.push([x,y]);return line.call(this,x,y);};
    proto.stroke=function(...args:Parameters<typeof stroke>){
      const path=paths.get(this);
      if(this.canvas.closest('[aria-label="RSI 14 / index pane"]') && this.lineWidth===2 && !this.getLineDash().length && path && path.length>=2)probe.rsiStrokes.push(path.map(p=>[...p]));
      return stroke.apply(this,args);
    };
  });
  const f=await fixtures(page,context);
  const bars=analysis.bars.slice(0,5);
  f.state.analysisOverride={...analysis,bars,indicators:{rsi_14:[10,10,null,20,20].map((value,i)=>({time:bars[i].time,value}))}};
  await page.goto('/');await page.getByRole('button',{name:'Market Movers',exact:true}).click();await page.getByRole('button',{name:'Analyze NSE:ALPHA'}).click();
  await expect(page.getByRole('group',{name:'RSI 14 / index pane',exact:true})).toBeVisible();
  for(const theme of ['Light theme','Dark theme']){
    await page.evaluate(()=>{(window as unknown as {rsiStrokes:number[][][]}).rsiStrokes=[];});
    await page.getByRole('button',{name:theme,exact:true}).click();
    await expect.poll(()=>page.evaluate(()=>(window as unknown as {rsiStrokes:number[][][]}).rsiStrokes.length)).toBeGreaterThan(0);
    await page.evaluate(()=>new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
    const strokes=await page.evaluate(()=>(window as unknown as {rsiStrokes:number[][][]}).rsiStrokes);
    const xs=strokes.flatMap(path=>path.map(p=>p[0]));const middle=(Math.min(...xs)+Math.max(...xs))/2;
    test.info().annotations.push({type:'native-rsi-canvas-strokes',description:JSON.stringify({theme,middle,strokes})});
    expect(strokes.filter(path=>Math.min(...path.map(p=>p[0]))<middle && Math.max(...path.map(p=>p[0]))>middle),'native canvas must not draw a connecting segment across null').toEqual([]);
    expect(strokes.some(path=>path.every(([x])=>x<middle)),'real line stroke left of gap').toBe(true);
    expect(strokes.some(path=>path.every(([x])=>x>middle)),'real line stroke right of gap').toBe(true);
  }
  await expect(page.locator('.analysis-native-chart [role="group"]')).toHaveCount(5);
  expect(f.errors).toEqual([]);expect(f.external).toEqual([]);
});

for(const width of [1440,390])test(`fixture-only connected analysis journey ${width}px`,async({page,context})=>{
  await page.setViewportSize({width,height:1000});const f=await fixtures(page,context);await page.goto('/');
  await page.getByRole('button',{name:'Market Movers',exact:true}).click();
  await expect(page.getByText('Market Closed. Showing last available data.')).toBeVisible();
  await noOverflow(page);
  await page.getByRole('tab',{name:'Gainers'}).focus();await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab',{name:'Losers'})).toBeFocused();await page.keyboard.press('Home');
  await expect(page.getByRole('tab',{name:'Gainers'})).toBeFocused();
  await page.getByRole('button',{name:'Analyze NSE:ALPHA'}).click();
  await expect(page.getByRole('heading',{name:'Targets',exact:true})).toBeVisible();
  await expect(page.getByTestId('analysis-disclaimer')).toHaveText(disclaimer);
  await expect(page.getByText('No news data available. All sources unreachable.')).toBeVisible();
  await expect(page.locator('.analysis-native-chart canvas').first()).toBeVisible();
  const volumePane=page.getByRole('group',{name:'Volume / shares pane',exact:true});
  const obvPane=page.getByRole('group',{name:'OBV / signed shares pane',exact:true});
  await expect(volumePane).toBeVisible();await expect(obvPane).toBeVisible();
  expect((await obvPane.boundingBox())!.y).toBeGreaterThanOrEqual((await volumePane.boundingBox())!.y+(await volumePane.boundingBox())!.height);
  await expect(page.locator('.analysis-native-chart [role="group"]')).toHaveCount(5);
  await page.getByRole('button',{name:'Bollinger overlay',exact:true}).click();
  const canvas=page.locator('.analysis-native-chart canvas').first();const box=await canvas.boundingBox();if(box)await page.mouse.move(box.x+box.width/2,box.y+40);
  await page.getByText('Daily data table',{exact:true}).click();
  await expect(page.getByRole('table',{name:'Adjusted daily data and server indicators'})).toBeVisible();
  await noOverflow(page);
  await page.getByRole('button',{name:'Light theme',exact:true}).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme','light');await noOverflow(page);
  await page.evaluate(()=>{(document.activeElement as HTMLElement)?.blur();window.scrollTo(0,0);});
  await page.screenshot({path:fileURLToPath(new URL(`../../docs/_work/phase-5-6-analysis-${width}-light.png`,import.meta.url)),fullPage:true});
  await page.getByRole('button',{name:'Dark theme',exact:true}).click();
  await page.getByRole('button',{name:'Market Movers',exact:true}).click();
  await page.getByRole('tab',{name:'Losers'}).click();await page.getByRole('button',{name:'Analyze NSE:BETA'}).click();
  await expect(page.getByRole('heading',{name:'Not Recommended'})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Targets',exact:true})).toHaveCount(0);
  await expect(page.getByText('RSI 22 is below 25.')).toBeVisible();
  await page.getByRole('button',{name:'Market Movers',exact:true}).click();await page.getByRole('tab',{name:'Gainers'}).click();
  await page.getByRole('button',{name:'Analyze NSE:GAMMA'}).click();
  await expect(page.getByText(cautious.caution!)).toBeVisible();await expect(page.getByRole('heading',{name:'Targets',exact:true})).toBeVisible();
  await page.evaluate(()=>{(document.activeElement as HTMLElement)?.blur();window.scrollTo(0,0);});
  await page.screenshot({path:fileURLToPath(new URL(`../../docs/_work/phase-5-6-cautious-${width}-dark.png`,import.meta.url)),fullPage:true});
  await noOverflow(page);expect(f.external).toEqual([]);expect(f.errors).toEqual([]);
});
for(const width of [1440,390])test(`fixture-only why failure and offline 503 ${width}px`,async({page,context})=>{
  await page.setViewportSize({width,height:1000});const f=await fixtures(page,context);f.state.whyError=true;await page.goto('/');
  await page.getByRole('button',{name:'Market Movers',exact:true}).click();await page.getByRole('button',{name:'Analyze NSE:ALPHA'}).click();
  await expect(page.getByRole('heading',{name:'Targets',exact:true})).toBeVisible();
  await expect(page.getByText('Explanation unavailable (synthetic fixture)')).toBeVisible();
  f.state.offline=true;await page.getByRole('button',{name:'Refresh analysis',exact:true}).click();
  await expect(page.getByText('Provider not connected (synthetic offline fixture)')).toBeVisible();
  await expect(page.getByRole('heading',{name:'Targets',exact:true})).toHaveCount(0);await expect(page.getByTestId('analysis-disclaimer')).toBeVisible();
  await page.getByRole('button',{name:'Market Movers',exact:true}).click();await expect(page.getByText('Provider not connected (synthetic offline fixture)').first()).toBeVisible();
  await expect(page.getByRole('button',{name:'Retry movers'})).toBeVisible();await noOverflow(page);
  expect(f.errors.filter(value=>!value.includes('503 (Service Unavailable)'))).toEqual([]);expect(f.external).toEqual([]);
  test.info().annotations.push({type:'expected-network-console',description:JSON.stringify(f.errors)});
});
test('fixture-only obsolete catalog navigation cannot replace newer stock',async({page,context})=>{
  const f=await fixtures(page,context);await page.goto('/');f.state.delayAlpha=true;
  await page.getByRole('button',{name:'Market Movers',exact:true}).click();await page.getByRole('button',{name:'Analyze NSE:ALPHA'}).click();
  await expect(page.getByText('Resolving stock in the current catalog…')).toBeVisible();
  await page.getByRole('button',{name:'Market Movers',exact:true}).click();await page.getByRole('button',{name:'Analyze NSE:GAMMA'}).click();
  await expect(page.getByRole('heading',{name:'GAMMA CAUTIOUS SYNTHETIC FIXTURE'})).toBeVisible();f.release();
  await expect(page.getByText(cautious.caution!)).toBeVisible();await expect(page.getByRole('heading',{name:'ALPHA SYNTHETIC FIXTURE'})).toHaveCount(0);
  expect(f.calls.filter(value=>value.includes('/analysis/NSE%3AALPHA'))).toEqual([]);expect(f.errors).toEqual([]);expect(f.external).toEqual([]);
});
