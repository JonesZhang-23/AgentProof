import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: 'tests',
  timeout: 90000,
  outputDir: '../.local/playwright-' + Date.now(),
  use: {
    baseURL: process.env.CONSOLE_URL || 'http://127.0.0.1:3194',
    viewport: { width: 1440, height: 960 },
    channel: process.env.BROWSER_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined),
  },
  webServer: process.env.CONSOLE_URL
    ? undefined
    : {
        command: 'npm run dev -- --host 127.0.0.1 --port 3194',
        url: 'http://127.0.0.1:3194',
        reuseExistingServer: !process.env.CI,
        timeout: 90000,
      },
});
