import { defineConfig } from '@playwright/test';
import base from './playwright.config';

export default defineConfig(base, {
  testMatch: 'workspace-visual.spec.ts',
  workers: 1,
  use: { serviceWorkers: 'block' },
  projects: (['chromium', 'firefox', 'webkit'] as const).map(browserName => ({name: browserName, use: {browserName}})),
});
