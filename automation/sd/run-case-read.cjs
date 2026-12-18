'use strict';

const collection = require('./case-read.postman_collection.json');
const newman = require('newman');

const allowedInstance = 'https://olcom2.dev.ezd';
const cases = {
  list: ['API-SD-LISTA-001', ['SD_JRWA', 'SD_CASE_SYMBOL']],
  details: ['API-SD-SZCZEGOLY-001', ['SD_CASE_ID', 'SD_CASE_SYMBOL', 'SD_CASE_TITLE', 'SD_JRWA']],
  documents: ['API-SD-DOKUMENTY-001', ['SD_CASE_ID', 'SD_DOCUMENT_ID', 'SD_DOCUMENT_TITLE']],
  document: ['API-SD-DOKUMENT-001', ['SD_DOCUMENT_ID', 'SD_DOCUMENT_SYMBOL', 'SD_DOCUMENT_TITLE']],
  attachments: ['API-SD-ZALACZNIKI-001', ['SD_DOCUMENT_ID', 'SD_ATTACHMENT_ID', 'SD_ATTACHMENT_NAME']],
  attachment: ['API-SD-PLIK-001', ['SD_ATTACHMENT_ID', 'SD_ATTACHMENT_NAME', 'SD_ATTACHMENT_MIME', 'SD_ATTACHMENT_SHA256']],
};
const command = process.argv[2] || 'list';
if (!Object.hasOwn(cases, command) || process.argv.length > 3) {
  console.error('Dostępne przypadki: ' + Object.keys(cases).join(', ') + '.');
  process.exit(2);
}
const [caseId, required] = cases[command];
const variables = ['SD_TOKEN', 'SD_STATION', ...required];
collection.item = collection.item.filter(item => item.name.startsWith(caseId + ' '));
const base = process.env.EZD_BASE_URL || allowedInstance;
if (base !== allowedInstance) {
  console.error('Ten pilot obsługuje wyłącznie https://olcom2.dev.ezd.');
  process.exit(2);
}
const missing = variables.filter(key => !process.env[key]?.trim());
if (missing.length) {
  console.error('Brak warunków początkowych: ' + missing.join(', '));
  process.exit(2);
}

newman.run({
  collection,
  environment: {
    name: 'SD – dane wykonania',
    values: [
      { key: 'base_url', value: base },
      ...variables.map(key => ({
        key: key.toLowerCase(), value: process.env[key].trim(),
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
  console.log(caseId + ' | ' + (failed ? 'FAIL' : 'PASS') +
    ' | HTTP ' + (status ?? 'brak odpowiedzi') +
    ' | asercje ' + ((assertions?.total ?? 0) - (assertions?.failed ?? 0)) +
    '/' + (assertions?.total ?? 0));
  for (const failure of run?.failures ?? []) {
    if (failure.error?.test) console.error(failure.error.test);
  }
  process.exitCode = failed ? 1 : 0;
});
