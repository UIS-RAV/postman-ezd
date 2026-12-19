'use strict';

const root = process.env.EZD_PLAYWRIGHT_ROOT || '/opt/ezd-playwright-ts';
require(root + '/node_modules/dotenv').config({ path: root + '/.env' });

module.exports = {
  testDir: '.',
  testMatch: 'finance-smoke.spec.cjs',
  timeout: 420_000,
  workers: 1,
  retries: 0,
  reporter: 'line',
  outputDir: process.env.SD_FINANCE_ARTIFACTS,
  use: {
    baseURL: `https://${process.env.SD_INSTANCE ?? 'olcom2'}.dev.ezd`,
    browserName: 'chromium',
    trace: 'off',
    screenshot: 'off',
    video: 'off',
  },
};
