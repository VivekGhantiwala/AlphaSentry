import { expect, test } from '@playwright/test';

test('offline demo exposes generated chart, forecast, options, and unavailable network context', async ({ page, baseURL }) => {
  expect(new URL(baseURL!).hostname).toBe('127.0.0.1');
  const marker=await page.request.get('/__demo_api/identity',{maxRedirects:0});
  expect(marker.status()).toBe(200);
  expect(await marker.json()).toMatchObject({profile:'synthetic-demo',run_id:expect.stringMatching(/^[a-f0-9]{32}$/)});
  const redirect=await page.request.get('/',{maxRedirects:0});
  expect(redirect.status()).toBe(302);expect(redirect.headers().location).toBe('/demo.html');
  const externalRequests: string[] = [];
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin === baseURL) await route.continue();
    else { externalRequests.push(url.href); await route.abort(); }
  });
  await page.goto('/demo.html');
  await expect(page).toHaveURL(/\/demo\.html$/);

  await expect(page.getByText('DEMO DATA · SYNTHETIC', { exact: true })).toBeVisible();
  await expect(page.getByText('AlphaSentry independently generated demo fixture', { exact: true })).toBeVisible();
  await expect(page.getByTestId('bar-count')).toContainText('180 bars');
  await expect(page.getByText('SIMULATED', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Prediction', exact: true }).click();
  await expect(page.getByText('Synthetic pipeline demo · no market-skill claim')).toBeVisible();
  await expect(page.getByText('Chance of positive after-cost return').first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Offline demo snapshot' })).toBeDisabled();
  await expect(page.getByText(/Daily learning:/)).toHaveCount(0);

  await page.getByRole('button', { name: 'Stock check', exact: true }).click();
  await expect(page.getByText('External fundamentals and news are disabled in offline demo mode.').first()).toBeVisible();

  await page.getByRole('link', { name: 'Signal Room', exact: true }).click();
  await page.locator('summary').filter({ hasText: 'Hypothetical option calculator' }).click();
  await expect(page.getByRole('table', { name: 'Model option chain' })).toBeVisible();
  await expect(page.getByText('MODEL VALUES · NOT QUOTES', { exact: true })).toBeVisible();
  expect(externalRequests).toEqual([]);
});
