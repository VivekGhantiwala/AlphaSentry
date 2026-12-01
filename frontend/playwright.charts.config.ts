import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e', testMatch: 'chart-interactions.spec.ts', fullyParallel: false, workers: 1,
  retries: 0, reporter: 'line', outputDir: '../docs/_work/chart-browser-results',
  use: { baseURL: 'http://127.0.0.1:4193', trace: 'retain-on-failure' },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 4193 --strictPort',
    url: 'http://127.0.0.1:4193', reuseExistingServer: false, timeout: 120_000,
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});
