import fs from 'node:fs';
import { chromium } from '@playwright/test';

// Run against an already running production preview (4176) and local API (8000).
const browser = await chromium.launch();
const runs = [];
try {
  for (const [device, width, height] of [['desktop', 1440, 1000], ['phone', 390, 844]]) {
    for (let run = 1; run <= 3; run++) {
      const context = await browser.newContext({ viewport: { width, height } });
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
      await page.addInitScript(() => {
        window.lab = { lcp: 0, cls: 0, longTasks: [] };
        new PerformanceObserver(list => { for (const entry of list.getEntries()) window.lab.lcp = entry.startTime; }).observe({ type: 'largest-contentful-paint', buffered: true });
        new PerformanceObserver(list => { for (const entry of list.getEntries()) if (!entry.hadRecentInput) window.lab.cls += entry.value; }).observe({ type: 'layout-shift', buffered: true });
        new PerformanceObserver(list => { for (const entry of list.getEntries()) window.lab.longTasks.push(entry.duration); }).observe({ type: 'longtask', buffered: true });
      });
      await page.goto('http://127.0.0.1:4176');
      await page.getByRole('table', { name: 'Model option chain' }).waitFor();
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const stats = await page.evaluate(() => {
        const nav = performance.getEntriesByType('navigation')[0];
        return { ...window.lab, domContentLoadedMs: nav.domContentLoadedEventEnd, loadMs: nav.loadEventEnd, overflow: document.documentElement.scrollWidth > innerWidth };
      });
      runs.push({ device, run, ...stats, errors });
      await context.close();
    }
  }
  const report = { date: new Date().toISOString().slice(0, 10), environment: { os: process.platform, chromium: browser.version(), node: process.version, build: 'Vite production preview, loopback API', conditions: 'Unthrottled; fresh browser context per run; no field traffic' }, limitations: 'Local lab only. Not field Core Web Vitals, INP, or a Lighthouse score. LCP/CLS captured at model-chain readiness.', runs };
  fs.writeFileSync(new URL('../../docs/performance-lab.json', import.meta.url), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report, null, 2));
} finally {
  await browser.close();
}
