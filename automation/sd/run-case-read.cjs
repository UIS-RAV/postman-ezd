'use strict';

const collection = require('./case-read.postman_collection.json');
const newman = require('newman');

const instance = process.env.SD_INSTANCE ?? 'olcom2';
if (!/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(instance)) throw new Error('Niepoprawna instancja SD');
const allowedInstance = `https://${instance}.dev.ezd`;
const cases = {
  list: ['API-SD-LISTA-001', ['SD_JRWA', 'SD_CASE_SYMBOL']],
  details: ['API-SD-SZCZEGOLY-001', ['SD_CASE_ID', 'SD_CASE_SYMBOL', 'SD_CASE_TITLE', 'SD_JRWA']],
  documents: ['API-SD-DOKUMENTY-001', ['SD_CASE_ID', 'SD_DOCUMENT_ID', 'SD_DOCUMENT_TITLE']],
  document: ['API-SD-DOKUMENT-001', ['SD_DOCUMENT_ID', 'SD_DOCUMENT_SYMBOL', 'SD_DOCUMENT_TITLE']],
  attachments: ['API-SD-ZALACZNIKI-001', ['SD_DOCUMENT_ID', 'SD_ATTACHMENT_ID', 'SD_ATTACHMENT_NAME']],
  attachment: ['API-SD-PLIK-001', ['SD_ATTACHMENT_ID', 'SD_ATTACHMENT_NAME', 'SD_ATTACHMENT_MIME', 'SD_ATTACHMENT_SHA256']],
  people: ['API-SD-INTERESANCI-001', ['SD_DOCUMENT_ID', 'SD_PERSON_ID', 'SD_PERSON_NAME']],
  person: ['API-SD-INTERESANT-001', ['SD_PERSON_ID', 'SD_PERSON_FIRST_NAME', 'SD_PERSON_LAST_NAME', 'SD_PERSON_NAME']],
  'folders-all': ['API-SD-PODTECZKI-001', ['SD_FOLDER_ID', 'SD_FOLDER_SYMBOL', 'SD_FOLDER_TITLE']],
  'folders-filter': ['API-SD-PODTECZKI-002', ['SD_JRWA', 'SD_FOLDER_YEAR', 'SD_FOLDER_EXPECTED']],
  'folders-empty': ['API-SD-PODTECZKI-003', ['SD_FOLDER_MISSING']],
  'person-cases': ['API-SD-SPRAWY-INTERESANTA-001', ['SD_PERSON_CASE_A_PESEL', 'SD_PERSON_CASE_A_ID', 'SD_PERSON_CASE_A_TITLE']],
  'person-cases-separated': ['API-SD-SPRAWY-INTERESANTA-002', [
    'SD_PERSON_CASE_A_PESEL', 'SD_PERSON_CASE_A_ID', 'SD_PERSON_CASE_A_TITLE',
    'SD_PERSON_CASE_B_PESEL', 'SD_PERSON_CASE_B_ID', 'SD_PERSON_CASE_B_TITLE',
  ]],
  'person-cases-empty': ['API-SD-SPRAWY-INTERESANTA-003', ['SD_PERSON_CASE_EMPTY_PESEL']],
  statement: ['API-SD-OSWIADCZENIA-001', [
    'SD_STATEMENT_FROM', 'SD_STATEMENT_TO', 'SD_STATEMENT_CONSENT_PESEL',
    'SD_STATEMENT_CONSENT_DATE', 'SD_STATEMENT_CONSENT_DOCUMENT',
  ]],
  'statement-empty': ['API-SD-OSWIADCZENIA-002', ['SD_STATEMENT_FROM', 'SD_STATEMENT_TO', 'SD_STATEMENT_ABSENT_PESEL']],
  'statement-types': ['API-SD-OSWIADCZENIA-003', [
    'SD_STATEMENT_FROM', 'SD_STATEMENT_TO', 'SD_STATEMENT_CONSENT_PESEL', 'SD_STATEMENT_CONSENT_DATE',
    'SD_STATEMENT_CONSENT_DOCUMENT', 'SD_STATEMENT_WITHDRAWAL_PESEL', 'SD_STATEMENT_WITHDRAWAL_DATE',
  ]],
  'delivery-confirmation': ['API-SD-POTWIERDZENIE-001', [
    'SD_DELIVERY_DOCUMENT_ID', 'SD_DELIVERY_SHIPMENT_ID', 'SD_DELIVERY_RKW', 'SD_DELIVERY_CONFIRMED_AT',
  ]],
  'station-documents': ['API-SD-DOKUMENTY-STANOWISKA-001', [
    'SD_STATION_DOC_DOCUMENT_ID', 'SD_STATION_DOC_SYMBOL', 'SD_STATION_DOC_TITLE', 'SD_STATION_DOC_RECEIVED_AT',
  ]],
};
for (const integration of ['radix', 'arisco']) {
  const prefix = 'API-SD-' + integration.toUpperCase();
  const variables = keys => keys.map(key => `SD_${integration.toUpperCase()}_${key}`);
  cases[integration + '-forms'] = [prefix + '-001', variables(['CODE', 'DESCRIPTION'])];
  cases[integration + '-documents'] = [prefix + '-002', variables([
    'CODE', 'DAY', 'DOCUMENT_ID', 'DOCUMENT_SYMBOL', 'CASE_ID', 'CASE_SYMBOL', 'REGISTERED_AT',
  ])];
}
const command = process.argv[2] || 'list';
const json = process.argv[3] === '--json';
if (!Object.hasOwn(cases, command) || process.argv.length > (json ? 4 : 3)) {
  console.error('Dostępne przypadki: ' + Object.keys(cases).join(', ') + '.');
  process.exit(2);
}
const [caseId, required] = cases[command];
const variables = ['SD_TOKEN', 'SD_STATION', ...required];
collection.item = collection.item.filter(item => item.name.startsWith(caseId + ' '));
const base = process.env.EZD_BASE_URL || allowedInstance;
if (base !== allowedInstance) {
  console.error('Adres API nie odpowiada wybranemu profilowi.');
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
  const statuses = run?.executions?.map(execution => execution.response?.code) ?? [];
  const status = statuses.find(code => code && code !== 200) ?? statuses[0];
  const expectedRequests = command === 'person-cases-separated' ? 2 : 1;
  const failed = error || !run || run.failures.length || assertions?.total !== 3 * expectedRequests;
  const blocked = error || statuses.length !== expectedRequests ||
    statuses.some(code => !code || [401, 403].includes(code));
  const outcome = blocked ? 'BLOCKED' : failed ? 'FAIL' : 'PASS';
  const checks = (run?.executions ?? []).flatMap(execution => {
    const item = collection.item.find(candidate => candidate.name === execution.item.name);
    if (!item) return [];
    const endpoint = item.request.url.path.at(-1);
    return (execution.assertions ?? []).flatMap(assertion => {
      const isStatic = item.event.some(event => event.script.exec.some(
        line => line.includes("pm.test('" + assertion.assertion + "',")));
      if (!isStatic) return [];
      let name = assertion.assertion;
      if (['statement', 'statement-types'].includes(command) && assertion.error && status === 200) {
        const people = execution.response.json()?.data?.pesel;
        const consent = people?.[process.env.SD_STATEMENT_CONSENT_PESEL];
        const withdrawal = people?.[process.env.SD_STATEMENT_WITHDRAWAL_PESEL];
        const fields = [];
        if (!consent) {
          const sameId = Object.values(people || {}).some(v =>
            String(v?.dokument_id) === process.env.SD_STATEMENT_CONSENT_DOCUMENT);
          fields.push(sameId ? 'inna osoba' : 'brak zgody');
        } else {
          if (consent.typ !== 'zgoda') fields.push('typ zgody');
          if (consent.data !== process.env.SD_STATEMENT_CONSENT_DATE) fields.push('data zgody');
          if (String(consent.dokument_id) !== process.env.SD_STATEMENT_CONSENT_DOCUMENT) fields.push('ID zgody');
        }
        if (command === 'statement-types') {
          if (!withdrawal) fields.push('brak rezygnacji');
          else if (withdrawal.typ !== 'rezygnacja') fields.push('typ rezygnacji');
          else if (withdrawal.data !== process.env.SD_STATEMENT_WITHDRAWAL_DATE) fields.push('data rezygnacji');
        }
        if (fields.length) name += ' — ' + fields.join(', ');
      }
      if (command === 'document' && assertion.error && name === 'Dane odpowiadają wskazanemu dokumentowi') {
        // Only static field names leave the worker. Never log response values.
        const row = execution.response.json()?.data;
        const fields = [];
        if (String(row?.dokument_id) !== process.env.SD_DOCUMENT_ID.trim()) fields.push('dokument_id');
        if (row?.symbol !== process.env.SD_DOCUMENT_SYMBOL.trim()) {
          fields.push(row?.symbol ? 'symbol (inny)' : 'symbol (brak wartości)');
        }
        if (row?.dokument_tytul !== process.env.SD_DOCUMENT_TITLE.trim()) fields.push('dokument_tytul');
        if (fields.length) name += ' — niezgodne pola: ' + fields.join(', ');
      }
      return [{ endpoint, name, passed: !assertion.error }];
    });
  });
  const result = {
    caseId,
    outcome,
    httpStatus: status ?? null,
    passedAssertions: (assertions?.total ?? 0) - (assertions?.failed ?? 0),
    totalAssertions: assertions?.total ?? 0,
    checks,
    requests: (run?.executions ?? []).map(execution => {
      const url = collection.item.find(item => item.name === execution.item.name)?.request.url;
      let body;
      try { body = execution.response?.json(); } catch { /* malformed JSON */ }
      return {
        method: 'GET', endpoint: url?.path.at(-1),
        parameters: (url?.query ?? []).filter(q => !q.disabled).map(q => q.key),
        http: execution.response?.code, ms: execution.response?.responseTime,
        code: Number.isInteger(body?.code) ? body.code : undefined,
        count: Array.isArray(body?.data) ? body.data.length : undefined,
      };
    }),
  };
  if (json) {
    console.log(JSON.stringify(result));
  } else {
    console.log(caseId + ' | ' + outcome + ' | HTTP ' + (status ?? 'brak odpowiedzi') +
      ' | asercje ' + result.passedAssertions + '/' + result.totalAssertions);
    for (const failure of run?.failures ?? []) {
      if (failure.error?.test) console.error(failure.error.test);
    }
  }
  process.exitCode = { PASS: 0, FAIL: 1, BLOCKED: 2 }[outcome];
});
