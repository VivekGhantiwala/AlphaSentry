import { defineConfig, devices } from '@playwright/test';
export default defineConfig({
  testDir:'./e2e',testMatch:'intelligence.spec.ts',workers:1,retries:0,timeout:45000,
  outputDir:'../docs/_work/phase-5-6-browser-results',reporter:[['line'],['json',{outputFile:'../docs/_work/phase-5-6-browser.json'}]],
  use:{baseURL:'http://127.0.0.1:4187',trace:'off',screenshot:'off',video:'off'},
  webServer:{command:'"C:/nvm4w/nodejs/node.exe" node_modules/vite/bin/vite.js --host 127.0.0.1 --port 4187 --strictPort',url:'http://127.0.0.1:4187',reuseExistingServer:false,timeout:120000},
  projects:[{name:'fixture-chromium',use:{...devices['Desktop Chrome']}}],
});
