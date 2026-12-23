'use strict';
const fs = require('node:fs');
const root = '/opt/ezd-playwright-ts';
const { test, expect } = require(root + '/node_modules/@playwright/test');
const { closureActor } = require(root + '/flows/ezd/CaseClosureFlow.ts');
const { sharingIdentity } = require(root + '/flows/ezd/CaseSharingFlow.ts');

async function chooseDate(page, input, iso) {
  const [year, month, day] = iso.split('-').map(Number);
  await input.click();
  const picker = page.locator('.uib-datepicker-popup:visible');
  await picker.locator('.uib-title').click();
  await picker.locator('.uib-title').click();
  const target = picker.locator('.uib-year button').filter({ hasText: String(year) });
  await expect(picker.locator('.uib-year').first()).toBeVisible();
  for (let i = 0; i < 15 && !(await target.count()); i++) {
    await picker.locator('.uib-left').click();
  }
  await target.click();
  await picker.locator('.uib-month button').nth(month - 1).click();
  const cell = picker.locator('.uib-day button').filter({ hasNot: page.locator('.text-muted') });
  await cell.filter({ hasText: new RegExp('^0?' + day + '$') }).click();
  const expected = new Intl.DateTimeFormat('pl-PL', {
    day: '2-digit', month: 'long', year: 'numeric', timeZone: 'Europe/Warsaw',
  }).format(new Date(iso + 'T12:00:00Z'));
  await expect(input).toHaveValue(expected);
}

test('Zasilanie — profil i zakończenie własnych spraw', async ({ browser }, info) => {
  const { station: requested, role, cases, check_jrwa, station_result } = JSON.parse(fs.readFileSync(process.env.SEED_MANIFEST, 'utf8'));
  test.setTimeout(120000 + cases.length * 90000);
  const contexts = [];
  try {
    const actor = await closureActor(browser, info, role, contexts);
    const { page } = actor;
    const origin = 'https://' + process.env.SD_INSTANCE + '.dev.ezd';
    expect(new URL(page.url()).origin).toBe(origin);
    const station = (await sharingIdentity(page)).stationId;
    expect(station).toMatch(/^[a-zA-Z0-9_.-]{1,128}$/);
    if (requested || !check_jrwa) {
      expect(station, 'Profil musi mieć aktywne stanowisko użytkownika API').toBe(requested);
    }
    if (check_jrwa) {
      expect(cases).toHaveLength(0);
      const available = await page.evaluate(async ({ station, code }) => {
        const service = window.angular.element(document.body).injector().get('RequestService');
        const result = await service.request('jrwa-new/get-jrwa-stanowiska',
          { stanowiskoId: station, new_informant_case: false, dokumentId: null }, { cache: false });
        return result.data.some(item => item.jrwa_symbol === code && item.jrwa_koncowa && item.jrwa_status === 'aktywny');
      }, { station, code: check_jrwa });
      expect(available, 'Brak aktywnej klasy końcowej JRWA ' + check_jrwa + ' na stanowisku ' + station).toBe(true);
      if (station_result) fs.writeFileSync(station_result, station, { mode: 0o600 });
    }
    for (const c of cases) {
      expect(c.id).toMatch(/^[1-9]\d*$/);
      console.log('Zakończenie', c.symbol, c.close);
      await page.goto(origin + '/sprawy/szczegoly/' + c.id + '/' + encodeURIComponent(station));
      await expect(page.getByText('Sprawa: ' + c.symbol, { exact: true })).toBeVisible({ timeout: 60000 });
      const state = actor.closure.state;
      await state.details();
      expect(await state.field('Tytuł sprawy')).toBe(c.title);
      expect(await state.field('Status sprawy')).toMatch(/^(Nowa|W toku)$/);
      const modal = await state.openStatus();
      await modal.locator('select[ng-model="nowyStatus.status"]').selectOption({ label: 'Zakończona' });
      await modal.locator('textarea[ng-model="nowyStatus.komentarz"]').fill('Dane testowe archiwum — ' + c.title);
      await chooseDate(page, modal.locator('#sprawa_data_faktycznego_zakonczenia'), c.close);
      const [response] = await Promise.all([
        page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api.php/sprawa/change-status'),
        modal.getByRole('button', { name: 'Zmień status', exact: true }).click(),
      ]);
      expect(response.status()).toBe(200);
      await expect(modal).toBeHidden({ timeout: 15000 });
      await expect.poll(() => state.field('Status sprawy')).toBe('Zakończona');
    }
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});
