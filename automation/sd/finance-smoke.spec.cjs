'use strict';

const fs = require('node:fs');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const root = process.env.EZD_PLAYWRIGHT_ROOT || '/opt/ezd-playwright-ts';
const { test, expect } = require(root + '/node_modules/@playwright/test');
const { closureActor } = require(root + '/flows/ezd/CaseClosureFlow.ts');
const { sharingIdentity } = require(root + '/flows/ezd/CaseSharingFlow.ts');
const { registerInvoiceForRejection } = require(root + '/flows/ezd/FinancialRejectionFlow.ts');
const runCommand = promisify(execFile);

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
    const merytoryczny = await sharingIdentity(await login('merytoryczny'));
    const skarbnik = await sharingIdentity(await login('skarbnik'));
    const invoice = await registerInvoiceForRejection(office, info, {
      nadzor, merytoryczny, rachunkowy: skarbnik, platnosci: skarbnik,
    });
    expect(invoice.id).toMatch(/^\d+$/);
    expect(invoice.data.title).toMatch(/^Faktura papierowa [a-f0-9]{8}$/);
    console.log(`Własna faktura testowa: ${invoice.number}, ID ${invoice.id}`);

    const command = `exec env SD_INSTANCE=${instance} python3 "$HOME/postman/api-tests/current/run-postman.py" `
      + modes.join(' ') + ` --finance-document-id ${invoice.id} --finance-document-title '${invoice.data.title}'`;
    const { stdout, stderr } = await runCommand('ssh', [
      '-n', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10',
      '--', process.env.SD_FINANCE_WORKER_HOST, command,
    ], { timeout: 120_000 });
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
      const passed = readBack.status === 200 && readBack.description === `Opis testowy SD - faktura ${invoice.id}`;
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
