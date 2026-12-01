import { defineConfig, devices } from '@playwright/test';
declare const process: { env: { ALPHASENTRY_E2E_PORT?: string } };

export default defineConfig({
  testDir: './demo',
  fullyParallel: false,
  retries: 0,
  reporter: 'line',
  use: {
    baseURL: `http://127.0.0.1:${Number(process.env.ALPHASENTRY_E2E_PORT ?? 4175)}`,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
  ],
});
