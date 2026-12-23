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

async function registerInvoice(page, info, actors, generated) {
  expect(generated.number).toMatch(/^FV\/\d{5}\/\d{2}\/\d{4}$/);
  expect(generated.title).toMatch(/^Faktura za [\p{L} ]+ – FV\/\d{5}\/\d{2}\/\d{4}$/u);
  expect(generated.title.endsWith(generated.number)).toBe(true);
  const form = new PaperInvoicePage(page, info);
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
  await form.assign(actors);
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

test('API SD: przygotowanie własnej faktury i weryfikacja finansowa', async ({ browser }, info) => {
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
