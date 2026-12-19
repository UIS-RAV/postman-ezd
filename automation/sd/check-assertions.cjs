'use strict';

const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const http = require('node:http');
const newman = require('newman');
const collection = require('./case-read.postman_collection.json');

const bytes = Buffer.from('Kontrolna zawartosc pliku SD');
const fixture = {
  sd_token: 'synthetic-only',
  sd_station: 'test_station',
  sd_case_id: '42',
  sd_case_symbol: 'FN.012.1.2026',
  sd_case_title: 'Sprawa kontrolna',
  sd_jrwa: '012',
  sd_document_id: '73',
  sd_document_symbol: 'FN.012.1.2026/73',
  sd_document_title: 'Dokument kontrolny',
  sd_attachment_id: '91',
  sd_attachment_name: 'fixture.txt',
  sd_attachment_mime: 'text/plain',
  sd_attachment_sha256: crypto.createHash('sha256').update(bytes).digest('hex'),
  sd_person_id: '19',
  sd_person_first_name: 'Testowy',
  sd_person_last_name: 'Automat',
  sd_person_name: 'Testowy Automat',
  sd_folder_id: '24',
  sd_folder_symbol: 'FN.012.2.2026',
  sd_folder_title: 'Podteczka kontrolna',
  sd_folder_year: '2026',
  sd_folder_expected: JSON.stringify([['24', 'FN.012.2.2026']]),
  sd_folder_missing: 'AUTO-SD-absent',
  sd_person_case_a_pesel: 'synthetic-a',
  sd_person_case_a_id: '31',
  sd_person_case_a_title: 'Sprawa osoby A',
  sd_person_case_b_pesel: 'synthetic-b',
  sd_person_case_b_id: '32',
  sd_person_case_b_title: 'Sprawa osoby B',
  sd_person_case_empty_pesel: 'synthetic-absent',
  sd_statement_from: '2026-01-01',
  sd_statement_to: '2026-01-31 23:59:59',
  sd_statement_consent_pesel: 'synthetic-consent',
  sd_statement_consent_date: '2026-01-02',
  sd_statement_consent_document: '81',
  sd_statement_withdrawal_pesel: 'synthetic-withdrawal',
  sd_statement_withdrawal_date: '2026-01-03',
  sd_statement_absent_pesel: 'synthetic-no-statement',
  sd_delivery_document_id: '83',
  sd_delivery_shipment_id: '102',
  sd_delivery_rkw: 'Rkw.7.2026',
  sd_delivery_confirmed_at: '2026-03-04 10:30:00',
};
const document = { dokument_id: 73, dokument_tytul: fixture.sd_document_title, symbol: fixture.sd_document_symbol };
const attachment = { file_id: 91, file_name: fixture.sd_attachment_name };
const person = {
  interesant_id: 19, interesant_typ: 'osoba', interesant_imie: fixture.sd_person_first_name,
  interesant_nazwisko: fixture.sd_person_last_name, interesant_nazwa: fixture.sd_person_name,
  interesant_pesel: null, interesant_nip: null,
};
const folder = { sprawa_id: 24, symbol: fixture.sd_folder_symbol, sprawa_tytul: fixture.sd_folder_title };
const caseA = { id: 31, tytul: fixture.sd_person_case_a_title };
const caseB = { id: 32, tytul: fixture.sd_person_case_b_title };
const personCases = {
  [fixture.sd_person_case_a_pesel]: [[caseA], [caseB]],
  [fixture.sd_person_case_b_pesel]: [[caseB], [caseA]],
  [fixture.sd_person_case_empty_pesel]: ['', [caseA]],
};
const statements = {
  pesel: {
    [fixture.sd_statement_consent_pesel]: { typ: 'zgoda', data: fixture.sd_statement_consent_date, dokument_id: 81 },
    [fixture.sd_statement_withdrawal_pesel]: { typ: 'rezygnacja', data: fixture.sd_statement_withdrawal_date },
  },
  regon: [],
};
const wrongStatements = {
  pesel: { ...statements.pesel,
    [fixture.sd_statement_consent_pesel]: { typ: 'rezygnacja' },
    [fixture.sd_statement_absent_pesel]: { typ: 'zgoda' },
  },
  regon: [],
};
const delivery = {
  id: 83, kod_przesylki: '102', numer_rkw: fixture.sd_delivery_rkw,
  data_potwierdzenia: fixture.sd_delivery_confirmed_at,
  zwrotka_niedostarczona_data: '', zwrotka_niedostarczona_przyczyna_zwrotu: '',
};
const responses = {
  'lista-spraw': [[{ sprawa_id: 42, symbol: fixture.sd_case_symbol, sprawa_tytul: fixture.sd_case_title }], []],
  'szczegoly-sprawy': [
    { sprawa_id: 42, symbol: fixture.sd_case_symbol, tytul_sprawy: fixture.sd_case_title, jrwa_symbol: '012' },
    { sprawa_id: 43, symbol: fixture.sd_case_symbol, tytul_sprawy: fixture.sd_case_title, jrwa_symbol: '012' },
  ],
  'lista-dokumentow-w-sprawie': [[document], [document, document]],
  'szczegoly-dokumentu': [document, { ...document, symbol: 'inny' }],
  'lista-zalacznikow-w-dokumencie': [[attachment], [{ ...attachment, file_name: 'inny.txt' }]],
  'wez-zalacznik': [
    { ...attachment, file_mime: 'text/plain', file_size: bytes.length, file_content: bytes.toString('base64') },
    { ...attachment, file_mime: 'text/plain', file_size: bytes.length, file_content: Buffer.alloc(bytes.length).toString('base64') },
  ],
  'lista-interesantow-w-dokumencie': [[{ id: 19, nazwa: fixture.sd_person_name }], []],
  'wez-interesanta': [[person], [{ ...person, interesant_typ: 'firma' }]],
  'lista-wszystkich-podteczek': [[folder], [{ ...folder, sprawa_id: 25 }]],
  'lista-podteczek': [[folder], [{ ...folder, symbol: 'FN.015.2.2025' }]],
  'get-oswiadczenia': [statements, wrongStatements],
  'potwierdzenia-dostarczenia': [
    [delivery, { ...delivery, kod_przesylki: '103' }],
    [{ ...delivery, data_potwierdzenia: '2026-03-05 10:30:00' }],
  ],
};
for (const [integration, code] of [['radix', 'GKEP'], ['arisco', 'DEK_ODP']]) {
  const sample = {
    code, description: 'Formularz kontrolny', day: '2026-03-04', document_id: '83',
    document_symbol: 'L.dz.45.2026', case_id: '42', case_symbol: 'Fn.3125.1.2026.CM',
    registered_at: '2026-03-04T10:30:00+01:00',
  };
  for (const [key, value] of Object.entries(sample)) fixture[`sd_${integration}_${key}`] = value;
  const form = { code, desc: sample.description };
  const document = {
    kod_formularza: code, dokument_id: 83, dokument_symbol: sample.document_symbol,
    sprawa_id: 42, sprawa_symbol: sample.case_symbol, dokument_data_rejestracji: '2026-03-04 10:30:00+01',
  };
  responses[integration + '-lista-formularzy'] = [[form], [{ ...form, desc: 'Inny opis' }]];
  responses[integration + '-lista-dokumentow'] = [[document], [{ ...document, sprawa_id: 43 }]];
}
Object.assign(fixture, {
  sd_station_doc_document_id: '83',
  sd_station_doc_symbol: 'L.dz.45.2026',
  sd_station_doc_title: 'Pismo próbne',
  sd_station_doc_received_at: '2026-03-04T10:30:00+01:00',
});
const stationDocument = {
  dokument_id: 83,
  symbol: fixture.sd_station_doc_symbol,
  dokument_tytul: Buffer.from(fixture.sd_station_doc_title, 'utf8').toString('base64'),
  data_wplywu: '2026-03-04 10:30:00+01',
};
responses['lista-dokumentow-przekazanych-na-stanowisko'] = [
  [stationDocument],
  [{ ...stationDocument, data_wplywu: '2026-03-04 10:31:00+01' }],
];
const modes = ['ok', 'mismatch', 'business-error'];
let mode;
let observed;

const server = http.createServer((request, response) => {
  const url = new URL(request.url, 'http://127.0.0.1');
  observed = { url, method: request.method, token: request.headers.ezdtoken };
  const endpoints = url.pathname.split('/');
  const endpoint = endpoints[endpoints.length - 1];
  const variants = endpoint === 'lista-spraw-interesanta' ? personCases[url.searchParams.get('pesel')]
    : endpoint === 'lista-podteczek' && url.searchParams.has('symbol_podteczki') ? [[], [folder]]
    : responses[endpoint];
  response.setHeader('content-type', 'application/json');
  response.end(JSON.stringify({
    code: mode === 'business-error' ? 400 : 200,
    message: 'synthetic fixture',
    data: variants?.[mode === 'mismatch' ? 1 : 0],
  }));
});

async function verify(port) {
  const values = Object.entries({ ...fixture, base_url: 'http://127.0.0.1:' + port })
    .map(([key, value]) => ({ key, value }));
  for (const item of collection.item) {
    for (mode of modes) {
      const result = await new Promise((resolve, reject) => {
        newman.run({
          collection: { ...collection, item: [item] },
          environment: { values },
          reporters: [],
        }, (error, summary) => error ? reject(error) : resolve(summary));
      });
      const { run } = result;
      assert.equal(observed.method, 'GET', item.name);
      assert.equal(observed.token, fixture.sd_token, item.name);
      assert.equal(observed.url.pathname, '/' + item.request.url.path.join('/'), item.name);
      for (const { key, value } of item.request.url.query) {
        const variable = value.match(/^\{\{([^}]+)\}\}$/)?.[1];
        assert.equal(observed.url.searchParams.get(key), variable ? fixture[variable] : value, item.name);
      }
      assert.equal(run.stats.assertions.total, 3, item.name);
      assert.equal(run.failures.length, mode === 'ok' ? 0 : 1,
        item.name + ' ' + mode + ': ' + run.failures.map(f => f.error.message).join('; '));
    }
    console.log(item.name.split(' ')[0] + ' — PASS: poprawna odpowiedź, rozbieżność i błąd biznesowy');
  }
}

server.listen(0, '127.0.0.1', async () => {
  try {
    await verify(server.address().port);
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  } finally {
    server.close();
  }
});
