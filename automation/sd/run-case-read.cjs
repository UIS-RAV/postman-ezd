'use strict';

const path = require('node:path');
const newman = require('newman');

const allowedInstance = 'https://olcom2.dev.ezd';
const variables = {
  SD_TOKEN: 'sd_token',
  SD_STATION: 'sd_station',
  SD_JRWA: 'sd_jrwa',
  SD_CASE_SYMBOL: 'sd_case_symbol',
};
const base = process.env.EZD_BASE_URL || allowedInstance;
if (base !== allowedInstance) {
  console.error('Ten pilot obsługuje wyłącznie https://olcom2.dev.ezd.');
  process.exit(2);
}
const missing = Object.keys(variables).filter(key => !process.env[key]?.trim());
if (missing.length) {
  console.error('Brak warunków początkowych: ' + missing.join(', '));
  process.exit(2);
}

newman.run({
  collection: path.join(__dirname, 'case-read.postman_collection.json'),
  environment: {
    name: 'SD – dane wykonania',
    values: [
      { key: 'base_url', value: base },
      ...Object.entries(variables).map(([key, variable]) => ({
        key: variable, value: process.env[key].trim(),
      })),
    ],
  },
  reporters: [],
  ignoreRedirects: true,
  timeoutRequest: 15000,
}, (error, summary) => {
  const run = summary?.run;
  const assertions = run?.stats?.assertions;
  const status = run?.executions?.[0]?.response?.code;
  const failed = error || !run || run.failures.length || assertions?.total !== 3;
  console.log('API-SD-LISTA-001 | ' + (failed ? 'FAIL' : 'PASS') +
    ' | HTTP ' + (status ?? 'brak odpowiedzi') +
    ' | asercje ' + ((assertions?.total ?? 0) - (assertions?.failed ?? 0)) +
    '/' + (assertions?.total ?? 0));
  for (const failure of run?.failures ?? []) {
    if (failure.error?.test) console.error(failure.error.test);
  }
  process.exitCode = failed ? 1 : 0;
});
