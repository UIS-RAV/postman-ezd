'use strict';

// Run the real helpers without a browser, eZD accounts or a network connection.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(__dirname + '/finance-smoke.spec.cjs', 'utf8');
const sandbox = {
  process: { env: {} }, URL, require: () => ({ test() {}, promisify() {} }), window: {},
};
vm.runInNewContext(source, sandbox);
const { deliveredLetter, invoiceActors } = sandbox;

const entry = { status_wyslania: 1, zwrotka_typ: null, zwrotka_data: 123,
  dokument_id: 17, dokument_wyslany_id: 52, numer_przesylki: 'Rkw.18.2026' };
const args = { stateName: 'kancelaria.dkw.sent', rejestr: 'rej_wyslanych', offset: 0, limit: 1, filtry: { year: 2026 } };
function sentPage(first, total, next) {
  function response(params) {
    return {
      url: () => 'https://example.test/api.php/dokument/get-all-dokumenty',
      request: () => ({ method: () => 'POST', postDataJSON: () => params }),
      ok: () => true, json: () => ({ resData: [[first, total]] }),
    };
  }
  return {
    goto() {},
    waitForResponse(match) {
      assert.equal(match(response({ ...args, stateName: 'kancelaria.dkp' })), false);
      assert.equal(match(response({ ...args, rejestr: 'other' })), false);
      assert.equal(match(response(args)), true);
      return response(args);
    },
    evaluate: (_, request) => next(request),
  };
}

test('DKW follows the next offset with original filters, excludes multiple receipts', async () => {
  const page = sentPage([{ ...entry, zwrotki: [{}] }], 2, request => {
    assert.equal(request.args.offset, 1);
    assert.equal(request.args.filtry, args.filtry);
    assert.ok(request.timeout > 0 && request.timeout <= 15000);
    return { resData: [[[entry], 2]] };
  });
  assert.equal((await deliveredLetter(page)).shipment_id, 52);
});

test('DKW stops on a match or end and rejects unconfirmed mail', async () => {
  assert.equal((await deliveredLetter(sentPage([entry], 1))).document_id, 17);
  await assert.rejects(deliveredLetter(sentPage([{ ...entry, zwrotka_data: 0 }], 1)), /Brak pasującej/);
  await assert.rejects(deliveredLetter(sentPage([], 0)), /Brak pasującej/);
});

test('invoice requires an eligible employee and the selected ID after assignment', async () => {
  const actor = { name: 'Jan Testowy', stationId: 'st1' };
  const employee = { user_name: 'Jan', user_surname: 'Testowy' };
  const stage = { stanowisko: { id: 'st1' }, user: { id: 4, name: actor.name } };
  const flow = { stanowiska: [stage.stanowisko], szablonyObiegu: [],
    input: { rachunkowy: stage }, userLists: { rachunkowy: [stage.user] } };
  const ctrl = { initialized: true, constantData: { obieg: flow } };
  sandbox.document = { body: {} };
  const services = { $http: { pendingRequests: [] }, CfgService: { get: () => ({ data: { users: [employee] } }) } };
  sandbox.window.angular = { element: () => ({ scope: () => ({ $ctrl: ctrl }),
    injector: () => ({ get: name => services[name] }) }) };
  const page = { locator: () => ({ evaluate: (fn, input) => fn({}, input) }) };
  const missing = async assigned => (await invoiceActors(page, { rachunkowy: actor }, assigned)).length;
  assert.equal(await missing(false), 0);
  employee.stanowisko_podstawa = 'zastepstwo';
  assert.equal(await missing(false), 1);
  assert.equal(await missing(true), 0);
  stage.user = { id: 5, name: actor.name };
  assert.equal(await missing(true), 1);
  flow.userLists.rachunkowy = [];
  assert.equal(await missing(true), 1);
});
