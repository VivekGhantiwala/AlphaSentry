import { stubHistoricalBars } from './history-fixture';
import { expect, test, type Page } from '@playwright/test';

const instruments = [
  {
    id: 'NSE:ALPHA', exchange: 'NSE', symbol: 'ALPHA', name: 'Alpha Industries',
    kind: 'cash', underlying: null, expiry: null, strike: null, lot_size: null,
    option_type: null,
  },
  {
    id: 'NFO:ALPHA26NOV100CE', exchange: 'NFO', symbol: 'ALPHA26NOV100CE',
    name: 'ALPHA26NOV100CE', kind: 'option', underlying: 'ALPHA', expiry: '2026-11-26',
    strike: 100, lot_size: 50, option_type: 'CE',
  },
];

async function stubEvidenceApi(page: Page) {
  await page.route('**/api/instruments?**', async (route) => {
    const query = new URL(route.request().url()).searchParams.get('query')?.toLowerCase() ?? '';
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        items: instruments.filter((item) =>
          `${item.id} ${item.name}`.toLowerCase().includes(query),
        ),
        next_cursor: null,
      }),
    });
  });

  await page.route('**/api/research/**', async (route) => {
    const url = new URL(route.request().url());
    const symbol = decodeURIComponent(url.pathname.split('/').at(-1) ?? '');
    const asOf = url.searchParams.get('as_of') ?? '2026-10-30';
    const isContract = symbol.startsWith('NFO:');
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        data_mode: 'historical',
        as_of: asOf,
        dataset_id: isContract ? null : 'dataset-sha-123',
        experiment_id: isContract ? null : 'experiment-123',
        model_id: isContract ? null : 'logistic-v1',
        score_semantics: 'Probability of positive next-session net return; not confidence or advice.',
        assumptions: ['Signal formed after session close.'],
        unavailable_reason: isContract ? 'Contract research is unavailable.' : null,
        status: isContract ? 'unavailable' : 'available',
        symbol,
        prediction: isContract ? null : 0.625,
      }),
    });
  });

  await page.route('**/api/experiments/experiment-123', (route) => route.fulfill({
    contentType: 'application/json',
    body: JSON.stringify({
      data_mode: 'historical',
      as_of: '2026-10-30',
      dataset_id: 'dataset-sha-123',
      experiment_id: 'experiment-123',
      model_id: 'logistic-v1',
      score_semantics: 'Saved out-of-sample experiment metrics; not a live forecast.',
      assumptions: ['No volume or market-impact screen in this initial software slice.'],
      unavailable_reason: null,
      manifest: {
        data: { coverage_start: '2024-01-01', coverage_end: '2026-10-30' },
        config: { top_k: 10, train_sessions: 252, validation_sessions: 63, test_sessions: 63, purge_sessions: 1 },
        hashes: { data_sha256: 'dataset-sha-123', model_sha256: 'model-sha-456', split_sha256: 'split-sha-789' },
      },
      metrics: {
        pr_auc: 0.41,
        pr_auc_status: 'available',
        precision_at_k: 0.52,
        prior_return_precision_at_k: 0.44,
        baseline_delta_precision_at_k: 0.08,
        brier_score: 0.19,
        turnover: 0.32,
        round_trip_cost_return: 0.001,
        maximum_drawdown: -0.12,
        sample_count: 1200,
        calibration_table: [{ bin: 0, count: 1200, mean_probability: 0.52, event_rate: 0.49 }],
        fold_statuses: [{ fold: 0, model: 'available', calibration: 'chronological validation' }],
      },
    }),
  }));
}

test.beforeEach(async ({ page }) => {
  await stubEvidenceApi(page);
  await stubHistoricalBars(page);
  await page.goto('/');
  await expect(page.getByTestId('price-chart')).toBeVisible();
});

test('links chart cutoff to research and opens chronological validation evidence', async ({ page }) => {
  await page.getByRole('searchbox').fill('NSE:ALPHA');
  await page.getByRole('button', { name: /NSE:ALPHA Alpha Industries/ }).click();
  await page.getByLabel('Analysis as of').fill('2026-09-30');

  await expect(page.getByTestId('chart-cutoff')).toHaveText('2026-09-30');
  await expect(page.getByTestId('research-cutoff')).toHaveText('2026-09-30');
  await expect(page.getByText('62.5%')).toBeVisible();

  const chart = await page.getByTestId('price-chart').elementHandle();
  await page.getByRole('button', { name: 'Open validation' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Validation evidence' })).toBeVisible();
  await expect(page.getByText('dataset-sha-123')).toBeVisible();
  await expect(page.getByText('Chronological fold 1')).toBeVisible();
  await expect(page.getByText(/Train 252.*Purge 1.*Validation 63.*Test 63/)).toBeVisible();

  await page.getByRole('button', { name: 'Beginner' }).click();
  await expect(page.getByText(/ranking quality when positive outcomes are uncommon/i)).toBeVisible();
  await expect(page.getByTestId('validation-metrics').getByText('0.410')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', { name: 'Open validation' })).toBeFocused();
  expect(await chart!.evaluate((node) => node.isConnected)).toBe(true);
  await page.getByRole('button', { name: 'View data table' }).click();
  await expect(page.getByRole('table', { name: 'NSE:ALPHA price data' }).locator('tbody tr').last()).toContainText('2026-09-30');
});

test('never silently substitutes underlying evidence for a derivative contract', async ({ page }) => {
  await page.getByRole('searchbox').fill('ALPHA26NOV100CE');
  await page.getByRole('button', { name: /NFO:ALPHA26NOV100CE/ }).click();

  await expect(page.getByRole('heading', { name: 'Instrument research' })).toBeVisible();
  await expect(page.getByText('Contract research is unavailable.')).toBeVisible();

  await page.getByRole('button', { name: 'Open underlying' }).click();
  await expect(page.getByRole('heading', { name: 'Underlying research' })).toBeVisible();
  await expect(page.getByText(/Selected derivative is not being scored/)).toBeVisible();
  await expect(page.getByText('62.5%')).toBeVisible();
});

test('validation stays usable at tablet and phone widths', async ({ page }) => {
  await page.setViewportSize({ width: 900, height: 900 });
  await page.getByRole('button', { name: 'Open validation' }).click();
  const validation = page.locator('.validation-view');
  await expect(validation.getByText('dataset-sha-123')).toBeVisible();
  expect((await validation.boundingBox())!.width).toBeGreaterThan(800);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Beginner' }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: '../build/visual/task-9-validation-mobile.png', fullPage: true });
  await page.getByRole('button', { name: 'Back to research' }).click();
  await expect(page.getByRole('button', { name: 'Open validation' })).toBeFocused();
});
