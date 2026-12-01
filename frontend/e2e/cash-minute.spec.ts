import {expect,test} from '@playwright/test';
import {analysis,instrument} from '../src/features/intelligence/tests/fixtures';

test('follow preserves inspected minutes, viewport and an accessible phone layout',async({page,baseURL},info)=>{
  const session='2026-11-27';const first=Date.parse(session+'T09:15:00+05:30')/1000;let reads=0;
  await page.clock.install({time:new Date(session+'T10:20:30+05:30')});
  await page.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin!==baseURL)return route.abort();const path=decodeURIComponent(u.pathname);if(!path.startsWith('/api/'))return route.continue();
    const send=(json:unknown)=>route.fulfill({json});if(path==='/api/market/status')return send({source_profile:'upstox-research',research_basis:'provider_reported',catalog_count:1});
    if(path==='/api/instruments')return send({items:[instrument],next_cursor:null});
    if(path.startsWith('/api/bars/'))return send({status:'available',symbol:instrument.id,as_of:session,source:'Synthetic daily fixture',bars:analysis.bars});
    if(path.includes('/cash/minutes/')){reads++;return send({symbol:instrument.id,session,source:'Synthetic minute fixture',stale:false,retrieved_at:session+'T10:20:30+05:30',bars:Array.from({length:66+reads-1},(_,i)=>({time:first+60*i,open:100+i/4,high:103+i/4,low:98+i/4,close:100+i/4+(i%2?1:-1),volume:300+((i*53)%750),forming:i===65+reads-1}))});}
    if(path.startsWith('/api/research/'))return send({status:'unavailable',assumptions:[],prediction:null});return route.fulfill({status:503,json:{detail:'Outside minute fixture'}});});
  await page.goto('/');await page.getByRole('button',{name:/NSE:ALPHA /}).click();expect(reads).toBe(0);await page.getByRole('button',{name:/Follow today/}).click();
  const feed=page.getByRole('region',{name:'Today minute monitor'}),desk=feed.getByRole('region',{name:'Cash price chart'});await expect(desk).toBeVisible();
  await desk.getByRole('button',{name:'15 bars'}).click();const plot=desk.locator('.cash-plot');const box=await plot.boundingBox();if(!box)throw new Error('No plot geometry');
  await page.mouse.move(box.x+80,box.y+70);await page.mouse.down();await page.mouse.move(box.x+box.width*.75,box.y+70,{steps:10});await page.mouse.up();
  const inspector=desk.getByRole('group',{name:'Inspect candle'});await inspector.focus();await inspector.press('ArrowLeft');const value=await inspector.innerText();const window=desk.getByLabel('Visible window');await expect(window).not.toBeEmpty();const before=await window.innerText();await page.clock.fastForward(61000);await expect.poll(()=>reads).toBe(2);await expect(window).toHaveText(before);await expect(inspector).toHaveText(value,{useInnerText:true});
  for(const width of [1440,390])for(const theme of ['dark','light']){await page.setViewportSize({width,height:860});await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);await desk.scrollIntoViewIfNeeded();await page.evaluate(()=>document.fonts.ready);await expect.poll(()=>desk.evaluate(e=>e.getBoundingClientRect().width)).toBeLessThanOrEqual(width);await desk.screenshot({path:info.outputPath(`minute-${width}-${theme}.png`),animations:'disabled'});}
  await feed.getByRole('button',{name:'Stop following'}).click();await page.clock.fastForward(120000);expect(reads).toBe(2);
});
