const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
(async()=>{
 const browser=await chromium.launch();
 try{
  const page=await browser.newPage();
  await page.goto('http://127.0.0.1:4174');
  await page.waitForSelector('#main-chart canvas');
  await page.locator('#open-universe').click();
  await page.locator('#universe-query').fill('not-a-symbol');
  assert.equal(await page.locator('.universe-search').evaluate(el=>getComputedStyle(el).outlineStyle),'solid','Focused search must have a visible focus treatment');
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#universe-dialog').evaluate(el=>el.open),false,'One Escape must close the dialog even with a populated search');
  console.log('PASS: Escape closes instrument search with typed text.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
