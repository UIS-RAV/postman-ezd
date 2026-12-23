'use strict';

const fs = require('node:fs');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const root = process.env.EZD_PLAYWRIGHT_ROOT || '/opt/ezd-playwright-ts';
const { test, expect } = require(root + '/node_modules/@playwright/test');
const { closureActor } = require(root + '/flows/ezd/CaseClosureFlow.ts');
const { sharingIdentity } = require(root + '/flows/ezd/CaseSharingFlow.ts');
const { PaperInvoicePage } = require(root + '/pages/ezd/PaperInvoicePage.ts');
const { FinancialRejectionPage } = require(root + '/pages/ezd/FinancialRejectionPage.ts');
const { getRegistrationData } = require(root + '/config/registration.ts');
const { invoicePdf } = require(root + '/config/paperInvoice.ts');
const runCommand = promisify(execFile);

// The labels may be visible before the default template and the employee directory are ready.
async function invoiceActors(page, actors, assigned) {
  const control = page.locator('.ui-select-container[ng-model="$ctrl.constantData.obieg.input.nadzor.stanowisko"]');
  return control.evaluate(async (el, { actors, assigned }) => {
    const angular = window.angular;
    const ctrl = angular.element(el).scope().$ctrl;
    const flow = ctrl.constantData.obieg;
    const injector = angular.element(document.body).injector();
    const pending = injector.get('$http').pendingRequests.some(r =>
      /faktury-szablony\/|get-required-form-faktura-obieg|get-stanowisko-info/.test(r.url));
    if (!ctrl.initialized || pending || !Array.isArray(flow.szablonyObiegu)) return ['inicjalizacja obiegu'];
    const missing = [];
    for (const [stage, actor] of Object.entries(actors)) {
      if (assigned) {
        const input = flow.input[stage];
        const users = flow.userLists[stage]?.filter(v => v.name === actor.name);
        if (!input || input.userReset || String(input.stanowisko?.id) !== actor.stationId ||
            users?.length !== 1 || !users[0].id || input.user?.id !== users[0].id ||
            input.user.name !== actor.name) missing.push(stage);
      } else {
        const station = flow.stanowiska?.filter(v => String(v.id) === actor.stationId);
        const info = await injector.get('CfgService').get('stanowiska/get-stanowisko-info', actor.stationId);
        const users = info?.data?.users?.filter(v => v.stanowisko_podstawa !== 'zastepstwo' &&
          (v.user_name + ' ' + v.user_surname).trim() === actor.name);
        if (station?.length !== 1 || users?.length !== 1) missing.push(stage);
      }
    }
    return missing;
  }, { actors, assigned });
}

async function assignInvoice(page, form, actors) {
  const deadline = Date.now() + 60000;
  const remaining = () => Math.max(1, deadline - Date.now());
  await expect.poll(() => invoiceActors(page, actors, false), {
    timeout: remaining(), message: 'Faktura — etapy bez gotowego stanowiska i jednoznacznej osoby',
  }).toEqual([]);
  await form.assign(actors);
  await expect.poll(() => invoiceActors(page, actors, true), {
    timeout: remaining(), message: 'Faktura — etapy bez potwierdzonej pary stanowisko i osoba przed zapisem',
  }).toEqual([]);
}

async function registerInvoice(page, info, actors, generated) {
  expect(generated.number).toMatch(/^FV\/\d{5}\/\d{2}\/\d{4}$/);
  expect(generated.title).toMatch(/^Faktura za [\p{L} ]+ – FV\/\d{5}\/\d{2}\/\d{4}$/u);
  expect(generated.title.endsWith(generated.number)).toBe(true);
  const form = new PaperInvoicePage(page, info);
  await readyDKP(page);
  await form.open();
  const party = await form.party();
  const now = new Date();
  const due = new Date(now);
  due.setDate(due.getDate() + 14);
  const format = date => new Intl.DateTimeFormat('pl-PL', { timeZone: 'Europe/Warsaw' }).format(date);
  const data = {
    title: generated.title, number: generated.number, gross: '123.00', net: '100.00',
    date: format(now), due: format(due), attachment: info.outputPath('faktura.pdf'),
  };
  fs.writeFileSync(data.attachment, invoicePdf([
    'DOKUMENT TESTOWY - NIE DO KSIEGOWANIA', data.title, 'Sprzedawca: ' + party.name,
    'Data: ' + data.date, 'Termin platnosci: ' + data.due,
    'Netto: 100.00 PLN', 'VAT: 23.00 PLN', 'Brutto: 123.00 PLN', 'Sposob platnosci: przelew',
  ]));
  await form.fill(data);
  await assignInvoice(page, form, actors);
  await form.capture('Faktura przed rejestracją', { expected: data, actors });
  const cfg = getRegistrationData();
  const [number] = await Promise.all([
    form.registration.save(data.title, cfg.documentRowSelector, cfg.documentLinkSelector),
    new FinancialRejectionPage(page, info, 'invoice').confirmDistinctInvoice(data.title, data.number, cfg.documentRowSelector),
  ]);
  const row = page.locator(cfg.documentRowSelector).filter({ hasText: number });
  await expect(row).toHaveCount(1, { timeout: 60000 });
  const id = await row.evaluate(e => String(window.angular.element(e).scope()?.value?.dokument_id || ''));
  return { id, number, data };
}

// Read the directory on the selected instance. Never pick an arbitrary employee.
async function directory(page, role) {
  const { getTestAccountDetails } = require(root + '/utils/testAccounts.cjs');
  const login = getTestAccountDetails(role).username;
  const picker = page.locator('su-dekretacja-dokumentu #stanowiska_ac_dekretacja');
  await picker.getByLabel('Select box activate').click();
  const search = page.getByRole('searchbox', { name: 'Select box' });
  await search.fill(login);
  const items = () => picker.evaluate((el, login) => {
    const row = el.querySelector('.ui-select-choices-row');
    if (!row) return [];
    return window.angular.element(row).scope().$select.items.flatMap(item =>
      (item.users || []).filter(user => user.user_username === login).map(user => ({
        station: item.id, name: item.name, id: Number(user.user_id), login,
        person: [user.user_name, user.user_surname].join(' ').trim(),
        unit: item.name.match(/\[([^\]]+)\]/)?.[1],
      })));
  }, login);
  try {
    await expect.poll(items, { timeout: 8000 }).not.toHaveLength(0);
    return await items();
  } finally {
    await search.press('Escape');
  }
}

async function deliveredLetter(page) {
  const endpoint = '/api.php/dokument/get-all-dokumenty';
  const deadline = Date.now() + 15000;
  const response = page.waitForResponse(r => {
    if (new URL(r.url()).pathname !== endpoint || r.request().method() !== 'POST') return false;
    const args = r.request().postDataJSON();
    return args?.stateName === 'kancelaria.dkw.sent' && args.rejestr === 'rej_wyslanych' &&
      Number(args.offset) === 0;
  }, { timeout: 15000 });
  const [current] = await Promise.all([response, page.goto('/dokumenty/dkw/wyslane/1', {
    waitUntil: 'domcontentloaded', timeout: 15000,
  })]);
  if (!current.ok()) throw Error('DKW HTTP ' + current.status());
  const args = current.request().postDataJSON();
  let data = await current.json();
  let offset = 0;
  // Continue from the actual first page, preserving station, filters and sort order.
  for (;;) {
    const rows = data?.resData?.[0]?.[0];
    const count = Number(data?.resData?.all ?? data?.resData?.[0]?.[1]);
    if (!Array.isArray(rows)) throw Error('Niepoprawna odpowiedź listy DKW');
    const entry = rows.find(v =>
      // Papierowa zwrotka bez typu albo UPD (1). Samo UPP (0) nie potwierdza doręczenia.
      v.status_wyslania === 1 && (v.zwrotka_typ == null || v.zwrotka_typ === 1) && v.zwrotka_data > 0 &&
      !v.zwrotki?.length && v.dokument_id > 0 && v.dokument_wyslany_id > 0 &&
      /^Rkw\.\d+\.\d+$/i.test(v.numer_przesylki));
    if (entry) return { document_id: entry.dokument_id, shipment_id: entry.dokument_wyslany_id,
      rkw: entry.numer_przesylki, received: entry.zwrotka_data };
    offset += rows.length;
    if (!rows.length || !Number.isSafeInteger(count) || offset >= count) {
      throw Error('Brak pasującej zwrotki, przejrzano ' + offset + ' wpisów DKW');
    }
    const timeout = deadline - Date.now();
    if (timeout <= 0) throw Error('Limit odczytu DKW po ' + offset + ' wpisach');
    data = await page.evaluate(async ({ endpoint, args, timeout }) => {
      const http = window.angular.element(document.body).injector().get('$http');
      return (await http.post(endpoint, args, { timeout })).data;
    }, { endpoint, args: { ...args, offset, limit: 100 }, timeout });
  }
}

async function ensurePreferred(page, own) {
  expect(String(own.id)).toMatch(/^[1-9][0-9]*$/);
  expect(own.box).toMatch(/^\/sdtest\d+\/SkrytkaESP$/);
  const edit = async () => {
    await page.goto('/interesant/' + own.id + '/edit');
    const box = page.locator('[ng-model="x.interesant_adres_skrytki"]:visible');
    await expect(box).toHaveValue(own.box);
    const field = page.locator('[ng-model="interesant.interesant_pesel"]:visible');
    if ((await field.inputValue()).replace(/\D/g,'') !== own.pesel) throw Error('Inna osoba');
    return page.locator('[ng-model="x.preferred"]:visible');
  };
  const preferred = await edit();
  if (await preferred.isChecked()) return;
  await preferred.check();
  const [resp] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api.php/interesant/edit-save'
      && r.request().method() === 'POST', { timeout: 15000 }),
    page.getByText('Zapisz interesanta', { exact: true }).filter({ visible: true }).click(),
  ]);
  const result = await resp.json();
  expect(resp.ok()).toBe(true);
  expect(String(result.resData.interesant_id)).toBe(String(own.id));
  await expect(await edit()).toBeChecked();
}

// Angular displays the DKP action before resolving the registry for its link.
async function readyDKP(page) {
  await page.goto('/dokumenty/dkp/1');
  const action = page.getByText('Zarejestruj dokument', { exact: true }).filter({ visible: true });
  await expect(action).toHaveAttribute('href', /\/dokumenty\/nowy-dokument\/[\w-]+(?:[?#]|$)/, { timeout: 60000 });
}

// A synthetic PESEL with a future birth date. Never reuse an existing person.
async function statement(page, consent) {
  const { randomInt } = require('node:crypto');
  const { DocumentRegistrationPage } = require(root + '/pages/ezd/DocumentRegistrationPage.ts');
  const first = consent ? ['Ewa', 'Joanna', 'Barbara'][randomInt(3)] : ['Jan', 'Adam', 'Tomasz'][randomInt(3)];
  const last = consent ? ['Nowicka', 'Wolska', 'Kowalska'][randomInt(3)] : ['Nowicki', 'Wolski', 'Kowalski'][randomInt(3)];
  const digits = '90' + randomInt(21, 33) + String(randomInt(1, 29)).padStart(2, '0')
    + randomInt(100, 1000) + (randomInt(5) * 2 + (consent ? 0 : 1));
  const sum = [...digits].reduce((n, d, i) => n + Number(d) * [1, 3, 7, 9][i % 4], 0);
  const pesel = digits + (10 - sum % 10) % 10;
  const box = '/sdtest' + randomInt(10000000, 100000000) + '/SkrytkaESP';
  const form = new DocumentRegistrationPage(page);
  await readyDKP(page);
  await form.open();
  const field = key => page.locator('[ng-model="' + key + '"]:visible');
  await field('modelSzablon').selectOption('OSW_1');
  await page.locator('[ng-click*="modal_interesanci.open"]:visible').click();
  await page.locator('button[ng-click*="addInteresant"]:visible').click();
  await field('interesant.interesant_typ').selectOption({ label: 'Osoba fizyczna' });
  await field('interesant.interesant_imie').fill(first);
  await field('interesant.interesant_nazwisko').fill(last);
  const id = field('interesant.interesant_pesel');
  await id.pressSequentially(pesel);
  await id.press('Tab');
  await page.locator('[ng-click="continueInteresantCreate()"]:not([disabled])').click({ timeout: 8000 });
  await field('x.adres').fill(box);
  await field('x.preferred').check();
  await page.locator('input[value="Zapisz interesanta"]:visible').click();
  const address = page.locator('#zgoda_skrytka');
  await expect(address).toBeEnabled({ timeout: 12000 });
  const tax = page.locator('tr').filter({ has: page.locator('#zgoda_2') });
  const choice = tax.locator('.text-left').filter({ hasText: consent ? /^\s*Zgoda\s*$/ : /^\s*Rezygnacja\s*$/ });
  await choice.locator('ins').click();
  await expect(choice.locator('input')).toBeChecked();
  await address.fill(box);
  const data = getRegistrationData();
  const title = (consent ? 'Zgoda na e-doręczenia' : 'Rezygnacja z e-doręczeń') + ' – ' + first + ' ' + last;
  await form.fillTitle(title);
  await form.attach(data.attachment);
  await require(root + '/utils/registrationDates.ts').completeRegistrationDates(page);
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api.php/dokument/save'
      && r.request().method() === 'POST', { timeout: 20000 }),
    page.getByRole('button', { name: 'Zapisz', exact: true }).click(),
  ]);
  expect(response.ok()).toBe(true);
  const saved = await response.json();
  expect(Number(saved.dokument_id)).toBeGreaterThan(0);
  const read = () => page.locator(data.documentRowSelector).evaluateAll((rows, id) => {
    const row = rows.map(e => window.angular.element(e).scope()?.value)
      .find(v => v && String(v.dokument_id) === String(id));
    return row && { title: row.dokument_tytul, date: row.dokument_data_rejestracji };
  }, saved.dokument_id);
  await expect.poll(read, { timeout: 15000 }).toMatchObject({ title });
  const { date } = await read();
  expect(date).toBeGreaterThan(0);
  // Read the parties of the saved ID directly through the same eZD service as the details view.
  const own = await page.evaluate(async id => {
    const service = window.angular.element(document.body).injector().get('DokumentyServices');
    const { data } = await service.getInteresanciDokumentu(id, true);
    if (!Array.isArray(data) || data.length !== 1) throw Error('Oczekiwano jednego interesanta pisma');
    const [x] = data;
    return { id: x.interesant_id, pesel: x.interesant_pesel, box: x.interesant_adres_skrytki };
  }, saved.dokument_id);
  if (String(own.pesel) !== pesel || own.box !== box) throw Error('Niezgodne dane osoby testowej');
  await ensurePreferred(page, own);
  return { pesel, document: saved.dokument_id, date };
}

async function registerIntegration(browser, info, contexts, page, recipient, source, station) {
  const { registerDocumentWithDecree } = require(root + '/flows/ezd/DecreedDocumentRegistrationFlow.ts');
  const own = JSON.parse(process.env.SD_INTEGRATION_CASE);
  const { system, code } = own;
  expect(['radix:GKEP', 'arisco:DEK_ODP']).toContain(system + ':' + code);
  const other = system === 'radix' ? 'arisco' : 'radix';
  expect(own.id).toMatch(/^[1-9]\d*$/);
  const { page: employee } = await closureActor(browser, info, process.env.SD_ROLE, contexts);
  const route = '/' + own.id + '/' + encodeURIComponent(station);
  await employee.goto('/sprawy/szczegoly' + route);
  expect(new URL(employee.url()).origin).toBe(process.env.BASE_URL);
  await expect(employee.getByText('Sprawa: ' + own.symbol, { exact: true })).toBeVisible();

  const data = getRegistrationData();
  const street = ['Lipowej', 'Leśnej', 'Makowej', 'Polnej'][require('node:crypto').randomInt(4)];
  const title = 'Deklaracja opłaty za odpady przy ul. ' + street + ' ' + require('node:crypto').randomInt(1, 200);
  await readyDKP(page);
  const number = await registerDocumentWithDecree(page, { data, title, source,
    recipients: [{ recipient, type: 'original' }], beforeSave: async () => {
      const toggle = page.locator('#dokument_view_for_' + system + '_forms');
      if (!(await toggle.isChecked())) await toggle.locator('+ ins').click();
      await expect(toggle).toBeChecked();
      const form = page.locator('select[ng-model="constantData.' + system + '_form"]');
      await form.selectOption(code);
      await expect(form).toHaveValue(code);
      await expect(page.locator('#dokument_view_for_' + other + '_forms:checked')).toHaveCount(0);
    } });
  const doc = await page.locator(data.documentRowSelector).filter({ hasText: number }).evaluate(el => {
    const v = window.angular.element(el).scope().value;
    return { id: v.dokument_id, title: v.dokument_tytul, symbol: v.rejestr_symbol_liczba };
  });
  expect(doc.title).toBe(title);
  expect(doc.symbol).toBe(number);
  expect(doc.id).toBeGreaterThan(0);

  await employee.goto('/sprawy/dokument' + route + '/1');
  await expect(employee.locator('body')).toContainText(own.symbol);
  const row = employee.locator('tbody tr').filter({ hasText: number }).filter({ hasText: '(ID ' + doc.id + ')' });
  await expect(row).toHaveCount(1, { timeout: 20000 });
  await expect(employee.locator('tbody input:checked')).toHaveCount(0);
  await row.locator('.checkmark').click();
  await expect(row.locator('input[type=checkbox]')).toBeChecked();
  await expect(employee.locator('tbody input:checked')).toHaveCount(1);
  await employee.getByText('Dodaj wybrane do sprawy', { exact: false }).click();
  await employee.waitForURL(url => url.pathname === '/sprawy/szczegoly' + route);
  await expect(employee.locator('body')).toContainText(number);
  return { id: doc.id, symbol: doc.symbol };
}

// The SD transfer operates on a station ID. A manager may have no personal
// assignment in the picker. Require the active role and exact organisational unit.
async function managerStation(page, station, recipient) {
  return page.evaluate(async ({ station, recipient }) => {
    const service = window.angular.element(document.body).injector().get('RequestService');
    const [roles, info] = await Promise.all([
      service.request('struktura-organizacyjna/get-pracownicy-by-roles', { roleFilter: '!Kierownik' }),
      service.request('stanowiska/get-all-stanowiska-info'),
    ]);
    const all = info.data;
    const unit = all[station]?.stanowisko?.ko_parent_id;
    if (!unit || all[recipient]?.stanowisko?.ko_parent_id !== unit) return null;
    const managers = Object.keys(roles.data).filter(id => {
      const row = all[id]?.stanowisko;
      return id !== recipient && row?.ko_parent_id === unit && Number(row.stanowisko_status) === 1 &&
        /^Kierownik /.test(row.stanowisko_nazwa) && roles.data[id]?.stanowisko_id === id;
    });
    return managers.length === 1 ? managers[0] : null;
  }, { station, recipient });
}

async function enableForms(browser, info, contexts, cases) {
  const keys = [];
  if (cases.includes('4887')) keys.push('radix_forms');
  if (cases.includes('4889')) keys.push('arisco_forms');
  expect(keys.length).toBeGreaterThan(0);
  const { page } = await closureActor(browser, info, 'admin', contexts);
  expect(new URL(page.url()).origin).toBe(process.env.BASE_URL);
  return page.evaluate(async keys => {
    const service = window.angular.element(document.body).injector().get('RequestService');
    const read = async () => {
      const result = await service.request('ustawienia/get-external-api-settings', {}, { cache: false });
      if (!result.data?.success || !result.data.resData) throw Error('Brak ustawień integracji');
      return result.data.resData;
    };
    const enabled = value => value === true || String(value) === '1';
    const current = await read();
    const changes = {};
    for (const key of keys) {
      const row = current[key];
      if (row?.key !== key || !/^[1-9]\d*$/.test(String(row.id))) throw Error('Nieznana integracja');
      if (enabled(row.active)) continue;
      if (![false, 0, '0'].includes(row.active)) throw Error('Nieznany stan integracji');
      changes[key] = { id: row.id, active: true };
    }
    const changed = Object.keys(changes);
    if (changed.length) {
      const saved = await service.request('ustawienia/update-external-api-settings', { params: changes });
      if (!saved.data?.success) throw Error('Nie zapisano ustawień integracji');
    }
    const verified = changed.length ? await read() : current;
    return { changed, active: keys.filter(k => verified[k]?.id === current[k].id && enabled(verified[k].active)) };
  }, keys);
}

async function liveSamples(browser, info) {
  const { registerDocumentWithDecree } = require(root + '/flows/ezd/DecreedDocumentRegistrationFlow.ts');
  const { DocumentRegistrationPage } = require(root + '/pages/ezd/DocumentRegistrationPage.ts');
  const { getDecreeCopyData } = require(root + '/config/decreeCopy.ts');
  const contexts = [], samples = { issues: [] };
  const checkpoint = () => {
    const file = process.env.SD_LIVE_FILE;
    fs.writeFileSync(file + '.tmp', JSON.stringify(samples), { mode: 0o600 });
    fs.renameSync(file + '.tmp', file);
  };
  let stage = 'kancelaria';
  const cases = process.env.SD_LIVE_CASES.split(',');
  const station = process.env.SD_STATION;
  try {
    if (process.env.SD_CHECK_FORMS === '1') {
      stage = 'integracja';
      samples.forms = await enableForms(browser, info, contexts, cases);
      return;
    }
    const { page } = await closureActor(browser, info, 'kancelaria', contexts);
    expect(new URL(page.url()).origin).toBe(process.env.BASE_URL);
    stage = process.env.SD_INTEGRATION_CASE ? 'integracja' : 'DKP';
    if (cases.some(id => ['4876', '4878'].includes(id))) {
      page.setDefaultTimeout(8000);
      samples.statements = {};
      try {
        samples.statements.consent = await statement(page, true);
        checkpoint();
        if (cases.includes('4878')) samples.statements.withdrawal = await statement(page, false);
      } catch (error) {
        const line = error.stack?.match(/finance-smoke[.]spec[.]cjs:(\d+)/);
        if (line) samples.failureLine = Number(line[1]);
        samples.issues.push('OSW_1');
        if (!samples.statements.consent) delete samples.statements;
        // Keep a saved consent if only the second registration failed.
      } finally {
        page.setDefaultTimeout(0);
      }
      if (cases.every(id => ['4876', '4878'].includes(id))) return;
    }
    if (cases.includes('4885')) {
      // A late DKP response must never serve as the reference for TC-4885.
      const tab = await page.context().newPage();
      try {
        samples.delivery = await deliveredLetter(tab);
        checkpoint();
      } catch (error) {
        samples.deliveryIssue = /^(DKW HTTP |Brak pasującej zwrotki|Limit odczytu DKW|Niepoprawna odpowiedź listy DKW)/.test(error.message)
          ? error.message : 'Nie udało się odczytać listy wysłanych DKW';
      } finally {
        await tab.close();
      }
      if (cases.length === 1) return;
    }
    await readyDKP(page);
    await new DocumentRegistrationPage(page).open();
    const matches = (await directory(page, process.env.SD_ROLE)).filter(r => r.station === station);
    expect(matches).toHaveLength(1);
    const [source] = matches;
    if (source.unit && cases.some(id => ['4881', '4882'].includes(id))) {
      try {
        const recipients = (await directory(page, 'jslowacki')).filter(r =>
          r.unit === source.unit && r.station !== station && r.id !== source.id);
        expect(recipients).toHaveLength(1);
        samples.transfer = { recipient_station: recipients[0].station, recipient_user_id: recipients[0].id };
        checkpoint();
        if (cases.includes('4881')) {
          const manager = await managerStation(page, station, recipients[0].station);
          expect(manager, 'Jednoznaczne stanowisko kierownika w komórce nadawcy').toBeTruthy();
          samples.transfer.source_manager_station = manager;
        }
      } catch {
        samples.issues.push('przekazanie');
      }
    }
    const decree = getDecreeCopyData();
    if (cases.some(id => ['4865', '4890', '4887', '4889'].includes(id))) {
      // Keep the full station label, even when several employees share the station.
      const option = source.name.match(/^(.+?) \[[^\]]+\] \(([^()]+)\)$/);
      expect(option).toBeTruthy();
      expect(source.id).toBeGreaterThan(0);
      expect(source.person).not.toBe('');
      expect(option[2].split(',').map(name => name.trim()).filter(name => name === source.person)).toHaveLength(1);
      const recipient = { role: process.env.SD_ROLE, login: source.login, query: source.login,
        position: option[1], name: source.person, option: source.name };
      if (process.env.SD_INTEGRATION_CASE) {
        samples.integration = await registerIntegration(browser, info, contexts, page, recipient, decree.source, station);
        return;
      }
      const data = getRegistrationData();
      const address = ' przy ul. ' + ['Polnej', 'Leśnej', 'Słonecznej', 'Spacerowej'][Math.floor(Math.random() * 4)]
        + ' ' + require('node:crypto').randomInt(1, 150) + ' lok. ' + require('node:crypto').randomInt(1, 60) + '.';
      const title = process.env.SD_JRWA === '3125'
        ? 'Podatek od nieruchomości' + address
        : 'Kopia akt nieruchomości' + address;
      await readyDKP(page);
      const number = await registerDocumentWithDecree(page, { data, title, source: decree.source,
        recipients: [{ recipient, type: 'original' }], beforeSave: async () => {} });
      const row = page.locator(data.documentRowSelector).filter({ hasText: number });
      await expect(row).toHaveCount(1, { timeout: 60000 });
      const doc = await row.evaluate(el => {
        const v = window.angular.element(el).scope().value;
        return { document_id: v.dokument_id, title: v.dokument_tytul, symbol: v.rejestr_symbol_liczba,
          received_at: new Date(v.dokument_data_otrzymania * 1000).toISOString() };
      });
      expect(doc.title).toBe(title);
      expect(doc.symbol).toBe(number);
      expect(doc.document_id).toBeGreaterThan(0);
      samples.document = doc;
    }
  } catch (error) {
    samples.issues.push(stage);
    const line = error.stack?.match(/finance-smoke[.]spec[.]cjs:(\d+)/);
    if (line) samples.failureLine = Number(line[1]);
    throw error;
  } finally {
    checkpoint();
    for (const context of contexts) await context.close();
  }
}

if (process.env.SD_LIVE_FILE) {
  test('API SD: dane stanowisk i pismo z DKP', async ({ browser }, info) => liveSamples(browser, info));
} else test('API SD: przygotowanie własnej faktury i weryfikacja finansowa', async ({ browser }, info) => {
  const modes = process.env.SD_FINANCE_MODES?.split(',') ?? [];
  expect(modes.length).toBeGreaterThan(0);
  expect(modes.every(mode => ['finance-description', 'finance-paid'].includes(mode))).toBe(true);
  const contexts = [];
  const instance = process.env.SD_INSTANCE ?? 'olcom2';
  expect(instance).toMatch(/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/);
  try {
    const login = async role => {
      const { page } = await closureActor(browser, info, role, contexts);
      expect(new URL(page.url()).origin).toBe(`https://${instance}.dev.ezd`);
      return page;
    };
    const office = await login('kancelaria');
    const supervisor = await login('kierownik_jst');
    const nadzor = await sharingIdentity(supervisor);
    const merytoryczny = await sharingIdentity(await login(process.env.SD_ROLE || 'merytoryczny'));
    const skarbnik = await sharingIdentity(await login('skarbnik'));
    const worker = 'exec env SD_INSTANCE=' + instance + ' python3 "$HOME/postman/api-tests/current/run-postman.py" ';
    const ssh = ['-n', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10',
      '--', process.env.SD_FINANCE_WORKER_HOST];
    const generated = await runCommand('ssh', [...ssh, worker + '--invoice-data'], { timeout: 30000 });
    const invoice = await registerInvoice(office, info, {
      nadzor, merytoryczny, rachunkowy: skarbnik, platnosci: skarbnik,
    }, JSON.parse(generated.stdout));
    expect(invoice.id).toMatch(/^\d+$/);
    console.log(`Własna faktura testowa: ${invoice.number}, ID ${invoice.id}`);

    const command = worker + modes.join(' ') + ` --finance-document-id ${invoice.id} --finance-document-title '${invoice.data.title}'`;
    const profile = process.env.SD_PROFILE_PATH;
    const input = profile ? fs.readFileSync(profile) : null;
    if (profile) fs.unlinkSync(profile);
    const task = runCommand('ssh', input ? [...ssh.slice(1), command + ' --profile-stdin'] : [...ssh, command],
      { timeout: 120_000 });
    if (input) task.child.stdin.end(input);
    const { stdout, stderr } = await task;
    if (stderr.trim()) console.log(stderr.trim());
    const results = JSON.parse(stdout);
    const description = results['4883'];
    if (description?.outcome === 'PASS') {
      const readBack = await supervisor.evaluate(async (id) => {
        const url = '/api.php/dokument/view-detail?' + new URLSearchParams({ id, zapisz_historie: '0' });
        const response = await fetch(url, { headers: { Accept: 'application/json' } });
        if (!response.ok) return { status: response.status };
        const body = await response.json();
        return { status: response.status, description: body.wartosciPodstawowe?.api_faktura_opis };
      }, invoice.id);
      const passed = readBack.status === 200 && readBack.description === `Potwierdzono zgodność z zamówieniem. ${invoice.data.title}`;
      description.checks.push({
        method: 'GET', endpoint: 'view-detail', namespace: 'dokument',
        name: 'Szczegóły faktury zwracają dokładny opis zapisany przez SD', passed,
      });
      description.total += 1;
      description.passed += Number(passed);
      description.outcome = passed ? 'PASS' : 'FAIL';
    }
    fs.writeFileSync(process.env.SD_FINANCE_RESULT, JSON.stringify(results), { mode: 0o600 });
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});
