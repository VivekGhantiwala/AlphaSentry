import { defineConfig, devices } from '@playwright/test';

const port=Number(process.env.ALPHASENTRY_E2E_PORT ?? 4175);
const baseURL=`http://127.0.0.1:${port}`;
export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  retries: 0,
  // These journeys restore chart state and resize examples; two workers produced
  // intermittent failures locally. CI matches the measured single-worker run.
  workers: process.env.CI ? 1 : undefined,
  reporter: 'line',
  use: {
    baseURL,
    trace: 'retain-on-failure',
  },
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${port} --strictPort`,
    env: { ALPHASENTRY_FIXTURE_SERVER: '1' },
    url: baseURL,
    reuseExistingServer: false,
    timeout: 120_000,
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
  ],
});
