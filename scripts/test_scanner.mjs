// Тесты логики страницы приватного режима (web/app/scanner.js, i18n.js) под Node.js, без браузера.
// Сюда же вынесены решения интерфейса, которые не требуют DOM: что делать со ссылкой бота, что показывать,
// пока оплата набирает подтверждения, когда перезапускать воркер после сбоя модуля.
//
// Запуск (нужен только Docker), из корня репозитория в Git Bash:
//   MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W)/web:/repo/web:ro" -v "$(pwd -W)/scripts:/repo/scripts:ro" \
//     -w /repo node:22-bookworm-slim node --test scripts/test_scanner.mjs
//
// Почти все тесты идут с поддельным WebAssembly-ядром и поддельным сервером. Два последних теста берут настоящий
// модуль (web/core/pkg) и настоящие блоки testnet; им нужен ключ в web/core/.local/ (он нигде не печатается).

import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

import { KEYS, hasAllLanguages, pickLang, t } from '../web/app/i18n.js';
import {
  BATCH_BLOCKS, DIVERSIFIER_OFFSET, MAX_BATCH_BYTES, MAX_NOTE_ATTEMPTS, MAX_WORKER_RESTARTS, POOL_TARGET, SENT_KEEP_BLOCKS,
  MAX_REQUEUES, ScanError, classifyKey, createScanner, isSettled, isTrap, linkDecision, lostByServer, newState, noteKey,
  paymentDropped, paymentPending, pendingInfo, scanFrom, trapAction,
} from '../web/app/scanner.js';

const KEY = `uviewtest1${'q'.repeat(200)}`; // не настоящий ключ: поддельное ядро его не разбирает
const TOKEN = 'tok_'.padEnd(43, 'x');
const NOW_MS = 1_800_000_000_000;
const FIRST_INDEX = BigInt(NOW_MS / 1000) + DIVERSIFIER_OFFSET;

// Поддельный сервер бота: помнит запросы, отдаёт состояние, «блоки» (в теле — просто диапазон).
//   extra        — дополнительные поля /api/state (scan_from, min_confirmations…);
//   answer       — ответ бота по одному платежу (по умолчанию recorded);
//   blocksStatus — код ответа /api/blocks (429 — «не частить»), blocksType — его Content-Type,
//   blocksPad    — сколько лишних байт дописать к телу (для проверки предела размера).
function fakeServer({ tip = 1000, free = 0, invoices = [], notesStatus = 200, shortBlocks = false, extra = {},
  answer = () => ({ result: 'recorded' }), blocksStatus = 200, blocksType = 'application/octet-stream', blocksPad = () => 0,
  stateStatus = 200 } = {}) {
  const server = { tip, free, invoices, notesStatus, shortBlocks, extra, answer, blocksStatus, blocksType, blocksPad, stateStatus,
    requests: [], pool: [], notes: [] };
  server.fetch = async (url, options = {}) => {
    const { pathname, searchParams } = new URL(url, 'http://bot.test');
    server.requests.push({ method: options.method || 'GET', url, headers: options.headers || {}, body: options.body });
    const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
    if (pathname !== '/api/blocks' && options.headers?.Authorization !== `Bearer ${TOKEN}`) return json({ error: 'unauthorized' }, 401);
    if (pathname === '/api/state') {
      if (server.stateStatus !== 200) return json({ error: 'rate_limited' }, server.stateStatus);
      return json({ user: 'u1', mode: 'private', lang: 'ru', network: 'test', free_addresses: server.free, tip: server.tip,
        open_invoices: server.invoices, closed_invoices: [], ...server.extra });
    }
    if (pathname === '/api/pool') {
      const { addresses } = JSON.parse(options.body);
      server.pool.push(...addresses);
      server.free += addresses.length;
      return json({ free_addresses: server.free, added: addresses.length });
    }
    if (pathname === '/api/notes') {
      if (server.notesStatus !== 200) return json({ error: server.notesStatus === 400 ? 'bad_notes' : 'rate_unavailable' }, server.notesStatus);
      const { notes } = JSON.parse(options.body);
      server.notes.push(...notes);
      return json({ results: notes.map((n) => ({ txid: n.txid, output_index: n.output_index, ...server.answer(n) })) });
    }
    if (pathname === '/api/blocks') {
      if (server.blocksStatus !== 200) return json({ error: 'rate_limited' }, server.blocksStatus);
      const start = Number(searchParams.get('start'));
      const end = Number(searchParams.get('end')) - (server.shortBlocks ? 1 : 0);
      const text = JSON.stringify({ start, end }).padEnd(server.blocksPad(start, end), ' ');
      return new Response(new TextEncoder().encode(text), { headers: server.blocksType ? { 'Content-Type': server.blocksType } : {} });
    }
    return json({ error: 'not_found' }, 404);
  };
  server.blockRanges = () => server.requests.filter((r) => r.url.startsWith('/api/blocks')).map((r) => r.url.split('?')[1]);
  return server;
}

// Поддельное ядро: адреса — «utest1addr<индекс>», в блоках находит заранее заданные платежи.
function fakeCore(found = []) {
  const calls = { derive: [], scan: [] };
  return {
    calls,
    derive_addresses(key, network, start, count) {
      assert.equal(key, KEY);
      calls.derive.push({ start, count });
      return JSON.stringify(Array.from({ length: count }, (_, i) => {
        const index = (BigInt(start) + BigInt(i)).toString();
        return { diversifier_index: index, address: `utest1addr${index}` };
      }));
    },
    scan_blocks(key, network, bytes) {
      assert.equal(key, KEY);
      const { start, end } = JSON.parse(new TextDecoder().decode(bytes));
      calls.scan.push([start, end]);
      const notes = found.filter((n) => n.height >= start && n.height <= end);
      return JSON.stringify({ blocks: end - start + 1, first_height: start, last_height: end, notes });
    },
  };
}

function payment(index, height, extra = {}) {
  return { txid: 'ab'.repeat(32), height, block_time: 1, value: 5000, pool: 'ironwood', output_index: 0,
    address: `utest1addr${index}`, diversifier_index: String(index), scope: 'external', is_change: false, ...extra };
}

function scannerFor(server, core, state) {
  const events = [];
  const saved = [];
  const scanner = createScanner({ core, fetch: server.fetch, key: KEY, network: 'test', token: TOKEN, state, now: () => NOW_MS,
    onEvent: (e) => events.push(e), save: (s) => saved.push(JSON.stringify(s)) });
  return { scanner, events, saved };
}

function assertKeyNeverSent(server) {
  for (const r of server.requests) {
    assert.ok(!r.url.includes(KEY) && !String(r.body ?? '').includes(KEY) && !JSON.stringify(r.headers).includes(KEY), `key leaked in ${r.url}`);
  }
}

test('first run: fills the pool from the clock-based index and starts at tip - 5', async () => {
  const server = fakeServer({ tip: 1000, free: 0 });
  const core = fakeCore();
  const { scanner, events, saved } = scannerFor(server, core, null);
  const state = await scanner.tick();

  assert.deepEqual(core.calls.derive, [{ start: FIRST_INDEX.toString(), count: POOL_TARGET }]);
  assert.equal(server.pool.length, 30);
  assert.equal(server.pool[0].address, `utest1addr${FIRST_INDEX}`);
  assert.equal(state.nextIndex, (FIRST_INDEX + 30n).toString());
  assert.deepEqual(state.ranges, [[FIRST_INDEX.toString(), (FIRST_INDEX + 30n).toString()]]);
  assert.deepEqual(server.blockRanges(), ['start=995&end=1000']);
  assert.equal(state.lastScanned, 1000);
  assert.deepEqual(events.map((e) => e.type), ['state', 'pool', 'progress', 'idle']);
  assert.ok(saved.length >= 2 && JSON.parse(saved.at(-1)).lastScanned === 1000);
  assertKeyNeverSent(server);
});

test('next ticks: no top-up while 10+ addresses are free, last 10 blocks are re-scanned', async () => {
  const server = fakeServer({ tip: 1000, free: 0 });
  const core = fakeCore();
  const { scanner } = scannerFor(server, core, null);
  await scanner.tick();
  server.tip = 1003;
  server.free = 12;
  await scanner.tick();
  assert.equal(core.calls.derive.length, 1);
  assert.deepEqual(server.blockRanges(), ['start=995&end=1000', 'start=991&end=1003']);

  server.free = 9; // стало меньше десяти — доводим до тридцати, продолжая с сохранённого индекса
  await scanner.tick();
  assert.deepEqual(core.calls.derive[1], { start: (FIRST_INDEX + 30n).toString(), count: 21 });
  assert.equal(server.free, 30);
  assert.deepEqual(scanner.state.ranges, [[FIRST_INDEX.toString(), (FIRST_INDEX + 51n).toString()]]);
});

test('catching up after a break goes in batches of at most 500 blocks', async () => {
  const server = fakeServer({ tip: 2300, free: 30 });
  const core = fakeCore();
  const state = { ...newState(), lastScanned: 1000 };
  const { scanner } = scannerFor(server, core, state);
  await scanner.tick();
  assert.deepEqual(core.calls.scan, [[991, 1490], [1491, 1990], [1991, 2300]]);
  assert.ok(core.calls.scan.every(([a, b]) => b - a + 1 <= BATCH_BLOCKS));
  assert.equal(scanner.state.lastScanned, 2300);

  server.tip = 2290; // вершина «откатилась» — не уходим за неё
  await scanner.tick();
  assert.deepEqual(core.calls.scan.at(-1), [2281, 2290]);
});

test('only payments to invoice addresses are reported, each once', async () => {
  const mine = Number(FIRST_INDEX) + 3;
  const found = [
    payment(mine, 998), // адрес из пула этой страницы
    payment(77, 999, { txid: 'cd'.repeat(32) }), // другое поступление кошелька: остаётся на устройстве
    payment(mine, 999, { txid: 'ef'.repeat(32), scope: 'internal' }), // сдача
    payment(55, 1000, { txid: '12'.repeat(32) }), // адрес открытого счёта из прошлого сеанса
  ];
  const server = fakeServer({ tip: 1000, free: 0, invoices: [{ number: 'INV-0001', address: 'utest1addr55', amount_zat: 5000, status: 'open' }] });
  const { scanner, events } = scannerFor(server, fakeCore(found), null);
  await scanner.tick();
  assert.deepEqual(server.notes.map((n) => n.txid), ['ab'.repeat(32), '12'.repeat(32)]);
  assert.equal(events.filter((e) => e.type === 'note').length, 2);
  assert.equal(events.filter((e) => e.type === 'state').length, 2); // после оплаты состояние запрошено заново

  server.tip = 1001;
  await scanner.tick(); // блоки 992..1001 проверены заново, но уже отправленное не шлётся
  assert.equal(server.notes.length, 2);
  assert.deepEqual(scanner.state.outbox, []);
  assertKeyNeverSent(server);
});

test('a payment waits in the outbox until the bot accepts it', async () => {
  const mine = Number(FIRST_INDEX) + 1;
  const server = fakeServer({ tip: 1000, free: 0, notesStatus: 503 });
  const { scanner, events } = scannerFor(server, fakeCore([payment(mine, 1000)]), null);
  await assert.rejects(scanner.tick(), (e) => e instanceof ScanError && e.code === 'rate_unavailable');
  assert.equal(scanner.state.outbox.length, 1);
  assert.equal(server.notes.length, 0);

  server.notesStatus = 200;
  server.tip = 1020; // даже если блок уже ушёл из окна перепроверки
  await scanner.tick();
  assert.equal(server.notes.length, 1);
  assert.equal(scanner.state.outbox.length, 0);
  assert.equal(events.filter((e) => e.type === 'note')[0].result.result, 'recorded');
});

test('errors: short block batch, revoked link, wrong network', async () => {
  const short = fakeServer({ tip: 1000, free: 30, shortBlocks: true });
  await assert.rejects(scannerFor(short, fakeCore(), null).scanner.tick(), (e) => e.code === 'incomplete_blocks');

  const server = fakeServer({ tip: 1000, free: 30 });
  const revoked = createScanner({ core: fakeCore(), fetch: server.fetch, key: KEY, network: 'test', token: 'old'.padEnd(43, 'y'), state: null });
  await assert.rejects(revoked.tick(), (e) => e.code === 'unauthorized' && e.status === 401);

  const main = createScanner({ core: fakeCore(), fetch: server.fetch, key: KEY, network: 'main', token: TOKEN, state: null });
  await assert.rejects(main.tick(), (e) => e.code === 'wrong_network');

  const offline = createScanner({ core: fakeCore(), fetch: async () => { throw new TypeError('fetch failed'); }, key: KEY, network: 'test', token: TOKEN, state: null });
  await assert.rejects(offline.tick(), (e) => e.code === 'network');
});

test('core errors never carry the key', async () => {
  const server = fakeServer({ tip: 1000, free: 0 });
  const core = { ...fakeCore(), derive_addresses: () => { throw new Error(`cannot use ${KEY}`); } };
  const { scanner } = scannerFor(server, core, null);
  await assert.rejects(scanner.tick(), (e) => e instanceof ScanError && !e.message.includes(KEY) && e.message.includes('[key]'));
});

test('key form: only viewing keys of this network pass, secrets are called out', () => {
  assert.equal(classifyKey(KEY, 'test'), 'ok');
  assert.equal(classifyKey(`  ${KEY}\n`, 'test'), 'ok');
  assert.equal(classifyKey(KEY, 'main'), 'not_ufvk');
  assert.equal(classifyKey(`uview1${'q'.repeat(200)}`, 'main'), 'ok');
  assert.equal(classifyKey('', 'test'), 'empty');
  assert.equal(classifyKey('uviewtest1short', 'test'), 'not_ufvk');
  assert.equal(classifyKey('utest1jgkpaj90fc222mn08ct46gp69ehg7exuz4fpnhlm03uv3zldpyzfz9wh4pcvxwdqxhdy4e3g52n0t3k5mn288gjnejgcgg0au5u0jnxn', 'test'), 'not_ufvk');
  const seed = 'abandon ability able about above absent absorb abstract absurd abuse access accident';
  assert.equal(classifyKey(seed, 'test'), 'secret');
  assert.equal(classifyKey(`${seed} ${seed}`.toUpperCase(), 'test'), 'secret');
  assert.equal(classifyKey('secret-extended-key-test1qqqqqqqq', 'test'), 'secret');
  assert.equal(classifyKey('AGE-SECRET-KEY-1QQQQQQQQQQQQ', 'test'), 'secret');
  assert.equal(classifyKey('a1'.repeat(32), 'test'), 'secret');
  assert.equal(classifyKey('KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWn', 'test'), 'secret');
});

test('page texts exist in Russian, Kazakh and English', () => {
  assert.ok(hasAllLanguages());
  assert.equal(pickLang('kk-KZ'), 'kk');
  assert.equal(pickLang(null, 'de', 'en-US'), 'en');
  assert.equal(pickLang('xx'), 'ru');
  assert.equal(t('pay_block', 'en', { height: 7 }), 'block 7');
  assert.notEqual(t('keep_open_title', 'kk'), t('keep_open_title', 'ru'));
});

// --- временный отказ бота: платёж не теряется --------------------------------------------------------

test('a transient rejection keeps the payment and it is sent again on the next tick', async () => {
  const mine = Number(FIRST_INDEX) + 1;
  for (const reason of ['above_tip', 'not_in_block', 'no_block_time']) {
    const server = fakeServer({ tip: 1000, free: 0, answer: () => ({ result: 'rejected', reason }) });
    const { scanner, events } = scannerFor(server, fakeCore([payment(mine, 1000)]), null);
    await scanner.tick();
    const k = noteKey(payment(mine, 1000));
    assert.equal(server.notes.length, 1, reason);
    assert.equal(scanner.state.outbox.length, 1, `${reason}: the payment stays queued`);
    assert.equal(scanner.state.sent[k], undefined, `${reason}: not marked as sent`);
    assert.equal(scanner.state.tries[k].n, 1);
    const shown = events.filter((e) => e.type === 'note');
    assert.deepEqual([shown.length, shown[0].result.retry, shown[0].result.reason], [1, true, reason]);

    server.answer = () => ({ result: 'recorded', confirmations: 1, needed: 3, final: false });
    server.tip = 1001;
    await scanner.tick();
    assert.equal(server.notes.length, 2, `${reason}: sent again`);
    assert.deepEqual(scanner.state.outbox, []);
    assert.equal(scanner.state.sent[k], 1000);
    assert.deepEqual(scanner.state.tries, {});
    assert.equal(events.filter((e) => e.type === 'note').at(-1).result.result, 'recorded');

    await scanner.tick(); // блок проверен заново, но платёж уже принят
    assert.equal(server.notes.length, 2);
  }
});

test('a payment is posted at most once per tick, however many batches the tick scans', async () => {
  const mine = Number(FIRST_INDEX) + 1;
  const server = fakeServer({ tip: 2300, free: 30, answer: () => ({ result: 'rejected', reason: 'no_block_time' }) });
  const state = { ...newState(), lastScanned: 1000, scanStart: 900, ranges: [[String(FIRST_INDEX), String(FIRST_INDEX + 30n)]] };
  const { scanner } = scannerFor(server, fakeCore([payment(mine, 1100)]), state);
  await scanner.tick(); // три пачки блоков, после каждой — отправка очереди
  assert.equal(server.blockRanges().length, 3);
  assert.equal(server.notes.length, 1);
  assert.equal(scanner.state.tries[noteKey(payment(mine, 1100))].n, 1);
  assert.equal(scanner.state.lastScanned, 2300);
  await scanner.tick(); // блок давно вышел из окна перепроверки, но платёж всё ещё в очереди
  assert.equal(server.notes.length, 2);
  assert.equal(scanner.state.outbox.length, 1);
});

test('transient retries are bounded: 20 attempts, or 200 blocks since the first rejection', async () => {
  const mine = Number(FIRST_INDEX) + 1;
  const k = noteKey(payment(mine, 1000));
  const server = fakeServer({ tip: 1000, free: 0, answer: () => ({ result: 'rejected', reason: 'not_in_block' }) });
  const { scanner, events } = scannerFor(server, fakeCore([payment(mine, 1000)]), null);
  for (let i = 1; i < MAX_NOTE_ATTEMPTS; i += 1) {
    await scanner.tick();
    assert.equal(server.notes.length, i);
    assert.equal(scanner.state.outbox.length, 1, `attempt ${i}: still queued`);
  }
  await scanner.tick(); // двадцатый отказ подряд: больше не шлём
  assert.equal(server.notes.length, MAX_NOTE_ATTEMPTS);
  assert.deepEqual(scanner.state.outbox, []);
  assert.equal(scanner.state.sent[k], 1000);
  assert.deepEqual(scanner.state.tries, {});
  const last = events.filter((e) => e.type === 'note').at(-1).result;
  assert.deepEqual([last.result, last.reason, last.gave_up, last.retry], ['rejected', 'not_in_block', true, undefined]);
  await scanner.tick();
  assert.equal(server.notes.length, MAX_NOTE_ATTEMPTS, 'a dropped payment is not posted again');

  // второй предел: сеть ушла вперёд больше чем на 200 блоков с первого отказа
  const slow = fakeServer({ tip: 1000, free: 0, answer: () => ({ result: 'rejected', reason: 'above_tip' }) });
  const second = scannerFor(slow, fakeCore([payment(mine, 1000)]), null).scanner;
  await second.tick();
  slow.tip = 1000 + SENT_KEEP_BLOCKS;
  await second.tick();
  assert.equal(second.state.outbox.length, 1, 'exactly 200 blocks later it is still retried');
  slow.tip = 1001 + SENT_KEEP_BLOCKS;
  await second.tick();
  assert.equal(slow.notes.length, 3);
  assert.deepEqual(second.state.outbox, []);
  assert.deepEqual(second.state.tries, {});
  await second.tick(); // блок с платежом уже далеко за окном перепроверки: больше он не всплывёт
  assert.equal(slow.notes.length, 3);
});

test('only a final answer settles a payment: bad_note and HTTP 400 are final, unknown answers are not', async () => {
  assert.ok(isSettled({ result: 'recorded' }) && isSettled({ result: 'duplicate' }) && isSettled({ result: 'ignored', reason: 'unknown_address' }));
  assert.ok(isSettled({ result: 'rejected', reason: 'bad_note' }));
  for (const result of [{ result: 'rejected', reason: 'above_tip' }, { result: 'rejected', reason: 'not_in_block' },
    { result: 'rejected', reason: 'no_block_time' }, { result: 'rejected', reason: 'something_new' }, { result: 'rejected' },
    { result: 'later' }, {}, null, undefined]) {
    assert.equal(isSettled(result), false, JSON.stringify(result));
  }

  const mine = Number(FIRST_INDEX) + 1;
  const k = noteKey(payment(mine, 1000));
  const bad = fakeServer({ tip: 1000, free: 0, answer: () => ({ result: 'rejected', reason: 'bad_note' }) });
  const first = scannerFor(bad, fakeCore([payment(mine, 1000)]), null).scanner;
  await first.tick();
  await first.tick();
  assert.equal(bad.notes.length, 1, 'bad_note is permanent: no second attempt');
  assert.equal(first.state.sent[k], 1000);

  const refused = fakeServer({ tip: 1000, free: 0, notesStatus: 400 });
  const second = scannerFor(refused, fakeCore([payment(mine, 1000)]), null);
  await second.scanner.tick();
  await second.scanner.tick();
  assert.equal(refused.requests.filter((r) => r.url === '/api/notes').length, 1, 'HTTP 400 for the whole request is permanent');
  assert.deepEqual(second.scanner.state.outbox, []);
  assert.equal(second.events.find((e) => e.type === 'note').result.reason, 'bad_notes');

  // ответа по платежу нет вовсе (список короче запроса) — считаем отказ временным
  const silent = fakeServer({ tip: 1000, free: 0 });
  const realFetch = silent.fetch;
  silent.fetch = async (url, options) => (url === '/api/notes'
    ? new Response(JSON.stringify({ results: [] }), { headers: { 'Content-Type': 'application/json' } })
    : realFetch(url, options));
  const third = scannerFor(silent, fakeCore([payment(mine, 1000)]), null).scanner;
  await third.tick();
  assert.equal(third.state.outbox.length, 1);
  assert.equal(third.state.tries[k].n, 1);
});

test('without a node the queue is not touched, so no attempt is wasted', async () => {
  const mine = Number(FIRST_INDEX) + 1;
  const server = fakeServer({ tip: 1000, free: 30, answer: () => ({ result: 'rejected', reason: 'no_block_time' }) });
  const state = { ...newState(), lastScanned: 1000, scanStart: 995, outbox: [payment(mine, 990)] };
  const { scanner } = scannerFor(server, fakeCore(), state);
  server.tip = null;
  await assert.rejects(scanner.tick(), (e) => e.code === 'node_unavailable');
  assert.equal(server.notes.length, 0);
  assert.deepEqual(scanner.state.tries, {});
  assert.equal(scanner.state.outbox.length, 1);
});

// --- с какого блока начинать ---------------------------------------------------------------------

test('first scan starts at scan_from when the bot gives it, and at tip - 5 otherwise', async () => {
  const none = { lastScanned: null };
  assert.equal(scanFrom(none, { tip: 1000, scan_from: 700 }), 700);
  assert.equal(scanFrom(none, { tip: 1000, scan_from: 999 }), 995, 'never later than tip - 5');
  assert.equal(scanFrom(none, { tip: 1000, scan_from: null }), 995);
  assert.equal(scanFrom(none, { tip: 1000 }), 995, 'an older server sends no scan_from');
  for (const junk of ['700', 0, -5, 1.5, NaN, {}, true]) assert.equal(scanFrom(none, { tip: 1000, scan_from: junk }), 995, String(junk));
  assert.equal(scanFrom(none, { tip: 3, scan_from: null }), 1);
  // состояние есть: обычная перепроверка последних 10 блоков…
  assert.equal(scanFrom({ lastScanned: 1000, scanStart: 700 }, { tip: 1003, scan_from: 700 }), 991);
  assert.equal(scanFrom({ lastScanned: 1000, scanStart: 700 }, { tip: 1003, scan_from: 998 }), 991);
  assert.equal(scanFrom({ lastScanned: 1000, scanStart: 700 }, { tip: 1003, scan_from: null }), 991);
  // …кроме случая, когда открытый счёт старше всего, что страница проверяла
  assert.equal(scanFrom({ lastScanned: 1000, scanStart: 995 }, { tip: 1003, scan_from: 700 }), 700);
  assert.equal(scanFrom({ lastScanned: 1000 }, { tip: 1003, scan_from: 700 }), 700, 'state saved by the previous version');
  assert.equal(scanFrom({ lastScanned: 1000 }, { tip: 1003, scan_from: 999 }), 991);

  const mine = Number(FIRST_INDEX) + 1;
  const invoice = { number: 'INV-0007', address: 'utest1addr55', amount_zat: 5000, status: 'open' };
  const server = fakeServer({ tip: 2000, free: 30, invoices: [invoice], extra: { scan_from: 801 } });
  const core = fakeCore([payment(55, 850, { txid: '77'.repeat(32) }), payment(mine, 1990)]);
  const { scanner, events, saved } = scannerFor(server, core, null);
  await scanner.tick();
  assert.deepEqual(core.calls.scan, [[801, 1300], [1301, 1800], [1801, 2000]]);
  assert.deepEqual(server.notes.map((n) => n.height), [850], 'the old payment to the open invoice is found');
  assert.equal(scanner.state.scanStart, 801);
  // долгая проверка: о каждой пачке сообщаем и после каждой сохраняемся
  assert.deepEqual(events.filter((e) => e.type === 'progress').map((e) => e.scanned), [1300, 1800, 2000]);
  for (const height of [1300, 1800, 2000]) assert.ok(saved.some((text) => JSON.parse(text).lastScanned === height), `saved at ${height}`);

  server.tip = 2001;
  await scanner.tick();
  assert.deepEqual(core.calls.scan.at(-1), [1991, 2001], 'afterwards only the last blocks are re-scanned');
});

test('an open invoice older than anything this page scanned sends the scan back once', async () => {
  const invoice = { number: 'INV-0003', address: 'utest1addr55', amount_zat: 5000, status: 'open' };
  const server = fakeServer({ tip: 1003, free: 30, invoices: [invoice], extra: { scan_from: 700 } });
  const core = fakeCore([payment(55, 720, { txid: '55'.repeat(32) })]);
  const state = { ...newState(), lastScanned: 1000, scanStart: 995 };
  const { scanner } = scannerFor(server, core, state);
  await scanner.tick();
  assert.deepEqual(core.calls.scan, [[700, 1003]]);
  assert.equal(server.notes.length, 1);
  assert.deepEqual([scanner.state.scanStart, scanner.state.lastScanned], [700, 1003]);
  server.tip = 1004;
  await scanner.tick();
  assert.deepEqual(core.calls.scan.at(-1), [994, 1004], 'no second trip back');
  assert.equal(server.notes.length, 1);
});

// --- ключ платежа ----------------------------------------------------------------------------------

test('the payment key includes the pool: output 0 in orchard and in ironwood are two payments', async () => {
  const mine = Number(FIRST_INDEX) + 2;
  const a = payment(mine, 999, { pool: 'orchard' });
  const b = payment(mine, 999, { pool: 'ironwood' });
  assert.equal(noteKey(a), `${'ab'.repeat(32)}:orchard:0:999`);
  assert.notEqual(noteKey(a), noteKey(b));
  const server = fakeServer({ tip: 1000, free: 0 });
  const { scanner, events } = scannerFor(server, fakeCore([a, b]), null);
  await scanner.tick();
  assert.deepEqual(server.notes.map((n) => n.pool), ['orchard', 'ironwood']);
  assert.deepEqual(events.filter((e) => e.type === 'note').map((e) => e.note.pool), ['orchard', 'ironwood']);
  assert.deepEqual(Object.keys(scanner.state.sent).sort(), [noteKey(b), noteKey(a)].sort());
  await scanner.tick();
  assert.equal(server.notes.length, 2);

  // состояние прежней версии помнит платёж под старым ключом: он уйдёт ещё раз, бот ответит «уже учтён»
  const old = { ...newState(), lastScanned: 1000, ranges: [[String(FIRST_INDEX), String(FIRST_INDEX + 30n)]],
    sent: { [`${'ab'.repeat(32)}:0:999`]: 999 } };
  delete old.tries;
  delete old.scanStart;
  const again = fakeServer({ tip: 1000, free: 30, answer: () => ({ result: 'duplicate' }) });
  const upgraded = scannerFor(again, fakeCore([b]), old).scanner;
  await upgraded.tick();
  assert.equal(again.notes.length, 1);
  assert.equal(upgraded.state.sent[noteKey(b)], 999);
  assert.equal(upgraded.state.v, 1);
});

// --- 429, тип содержимого, размер пачки --------------------------------------------------------------

test('429 rate_limited is not an error: the tick ends quietly and the next one carries on', async () => {
  const server = fakeServer({ tip: 2300, free: 30 });
  const core = fakeCore();
  const { scanner, events } = scannerFor(server, core, { ...newState(), lastScanned: 1000, scanStart: 900 });
  const realFetch = server.fetch;
  let blockRequests = 0;
  server.fetch = async (url, options) => {
    if (url.startsWith('/api/blocks')) {
      blockRequests += 1;
      if (blockRequests === 2) return new Response(JSON.stringify({ error: 'rate_limited' }), { status: 429, headers: { 'Content-Type': 'application/json' } });
    }
    return realFetch(url, options);
  };
  const limited = scannerFor(server, core, scanner.state);
  await limited.scanner.tick(); // вторая пачка упёрлась в ограничение
  assert.deepEqual(core.calls.scan, [[991, 1490]]);
  assert.equal(limited.scanner.state.lastScanned, 1490, 'the finished batch is kept');
  assert.deepEqual(limited.events.at(-1), { type: 'idle', scanned: 1490, tip: 2300, limited: true });
  assert.ok(!limited.events.some((e) => e.type === 'error'));
  await limited.scanner.tick();
  assert.deepEqual(core.calls.scan.slice(1), [[1481, 1980], [1981, 2300]]);
  assert.deepEqual(limited.events.at(-1), { type: 'idle', scanned: 2300, tip: 2300 });
  assert.equal(events.length, 0);

  // то же, если ограничение пришло на самом первом запросе
  const busy = fakeServer({ tip: 1000, free: 30, stateStatus: 429 });
  const early = scannerFor(busy, fakeCore(), { ...newState(), lastScanned: 990, scanStart: 900 });
  await early.scanner.tick();
  assert.deepEqual(early.events, [{ type: 'idle', scanned: 990, tip: 990, limited: true }]);
});

test('a block response that is not application/octet-stream never reaches the decoder', async () => {
  for (const type of ['text/html; charset=utf-8', 'application/json', '']) {
    const server = fakeServer({ tip: 1000, free: 30, blocksType: type });
    const core = fakeCore();
    await assert.rejects(scannerFor(server, core, null).scanner.tick(), (e) => e instanceof ScanError && e.code === 'bad_blocks', type);
    assert.equal(core.calls.scan.length, 0, type);
  }
  const fine = fakeServer({ tip: 1000, free: 30, blocksType: 'Application/Octet-Stream; charset=binary' });
  const core = fakeCore();
  await scannerFor(fine, core, null).scanner.tick();
  assert.equal(core.calls.scan.length, 1);
});

test('a batch above 8 MiB is asked again in smaller pieces, not passed to the module', async () => {
  // пачки шире 100 блоков «весят» больше предела
  const server = fakeServer({ tip: 1300, free: 30, blocksPad: (start, end) => (end - start + 1 > 100 ? MAX_BATCH_BYTES + 1 : 0) });
  const core = fakeCore();
  const { scanner } = scannerFor(server, core, { ...newState(), lastScanned: 1000, scanStart: 900 });
  await scanner.tick();
  assert.deepEqual(server.blockRanges().slice(0, 3), ['start=991&end=1300', 'start=991&end=1115', 'start=991&end=1021']);
  assert.ok(core.calls.scan.length > 0 && core.calls.scan.every(([a, b]) => b - a + 1 <= 100));
  assert.equal(scanner.state.lastScanned, 1300);

  const huge = fakeServer({ tip: 1000, free: 30, blocksPad: () => MAX_BATCH_BYTES + 1 });
  const none = fakeCore();
  await assert.rejects(scannerFor(huge, none, { ...newState(), lastScanned: 1000, scanStart: 900 }).scanner.tick(), (e) => e.code === 'bad_blocks');
  assert.equal(none.calls.scan.length, 0);
});

// --- сбой модуля -------------------------------------------------------------------------------------

test('a WebAssembly trap is reported as wasm_trap, and the page restarts the worker three times at most', async () => {
  assert.ok(isTrap(new WebAssembly.RuntimeError('unreachable')));
  assert.ok(isTrap(new RangeError('Maximum call stack size exceeded')));
  assert.ok(!isTrap(new Error('cannot decode a compact block of the batch')) && !isTrap(new TypeError('x')) && !isTrap(null));

  const server = fakeServer({ tip: 1000, free: 30 });
  const core = { ...fakeCore(), scan_blocks: () => { throw new WebAssembly.RuntimeError('unreachable'); } };
  const { scanner, events } = scannerFor(server, core, null);
  await assert.rejects(scanner.tick(), (e) => e instanceof ScanError && e.code === 'wasm_trap');
  assert.equal(scanner.state.lastScanned, null, 'nothing is marked as scanned');
  assert.ok(!events.some((e) => e.type === 'idle'));

  const derive = { ...fakeCore(), derive_addresses: () => { throw new WebAssembly.RuntimeError('memory access out of bounds'); } };
  await assert.rejects(scannerFor(fakeServer({ free: 0 }), derive, null).scanner.tick(), (e) => e.code === 'wasm_trap');

  // обычная ошибка модуля — не сбой: воркер менять незачем
  const plain = { ...fakeCore(), scan_blocks: () => { throw new Error('compact block hash must be 32 bytes'); } };
  await assert.rejects(scannerFor(fakeServer({ free: 30 }), plain, null).scanner.tick(),
    (e) => e.code === 'core: compact block hash must be 32 bytes');

  assert.equal(MAX_WORKER_RESTARTS, 3);
  assert.deepEqual([0, 1, 2, 3, 4].map(trapAction), ['restart', 'restart', 'restart', 'give_up', 'give_up']);
});

// --- ссылка бота -------------------------------------------------------------------------------------

test('link handling: a new token is checked first and never replaces the session by itself', () => {
  const session = { storedToken: 'old-token', storedUser: 'aa11', hasKey: true };
  const valid = (user) => ({ ok: true, user });

  // без новой ссылки ничего проверять не надо
  assert.equal(linkDecision({ ...session }), 'stored');
  assert.equal(linkDecision({ ...session, linkToken: null }), 'stored');
  assert.equal(linkDecision({ ...session, linkToken: 'old-token' }), 'stored');
  assert.equal(linkDecision({}), 'stored');
  // новая ссылка: сначала запрос к серверу, до ответа сеанс не трогаем
  assert.equal(linkDecision({ ...session, linkToken: 'new-token' }), 'check');
  assert.equal(linkDecision({ linkToken: 'new-token' }), 'check');

  // сервер ссылку не принял: сохранённый сеанс остаётся
  assert.equal(linkDecision({ ...session, linkToken: 'forged', check: { ok: false, status: 401 } }), 'stale');
  assert.equal(linkDecision({ linkToken: 'forged', check: { ok: false, status: 401 } }), 'expired');
  assert.equal(linkDecision({ storedUser: 'aa11', hasKey: true, linkToken: 'forged', check: { ok: false, status: 401 } }), 'expired');
  // проверить не вышло: ничего не меняем
  for (const status of [0, 429, 500, 502]) {
    assert.equal(linkDecision({ ...session, linkToken: 'new-token', check: { ok: false, status } }), 'offline', String(status));
  }

  // тот же аккаунт: новый токен вместо старого, ключ остаётся
  assert.equal(linkDecision({ ...session, linkToken: 'new-token', check: valid('aa11') }), 'accept');
  assert.equal(linkDecision({ storedUser: 'aa11', hasKey: true, linkToken: 'new-token', check: valid('aa11') }), 'accept');
  // в браузере ничего нет: просто берём ссылку
  assert.equal(linkDecision({ linkToken: 'new-token', check: valid('bb22') }), 'accept');
  // другой аккаунт: только с согласия пользователя, даже если ключа ещё нет
  assert.equal(linkDecision({ ...session, linkToken: 'new-token', check: valid('bb22') }), 'confirm');
  assert.equal(linkDecision({ ...session, hasKey: false, linkToken: 'new-token', check: valid('bb22') }), 'confirm');
  // ключ есть, а чей он — неизвестно: тоже спрашиваем
  assert.equal(linkDecision({ hasKey: true, linkToken: 'new-token', check: valid('bb22') }), 'confirm');
  // прежняя версия хранила номер Telegram, а не непрозрачную строку: совпадения нет — спрашиваем, а не стираем молча
  assert.equal(linkDecision({ ...session, storedUser: '123456789', linkToken: 'new-token', check: valid('aa11') }), 'confirm');
  assert.equal(linkDecision({ ...session, storedUser: 77, linkToken: 'new-token', check: valid('77') }), 'accept');
});

// --- подтверждения -----------------------------------------------------------------------------------

test('confirmations: what the page shows for an invoice and for a payment', () => {
  const inv = { number: 'INV-0001', status: 'open', amount_zat: 5000, paid_zat: 0 };
  // сервер прежней версии полей не присылает — показывать нечего
  assert.equal(pendingInfo(inv, 3), null);
  assert.equal(pendingInfo({ ...inv, pending_zat: 0, pending_confirmations: null }, 3), null);
  assert.equal(pendingInfo(null, 3), null);
  assert.equal(pendingInfo({ ...inv, pending_zat: '5000' }, 3), null);
  assert.deepEqual(pendingInfo({ ...inv, pending_zat: 5000, pending_confirmations: 1 }, 3), { zat: 5000, have: 1, need: 3 });
  assert.deepEqual(pendingInfo({ ...inv, pending_zat: 5000, pending_confirmations: 7 }, 3), { zat: 5000, have: 3, need: 3 });
  assert.deepEqual(pendingInfo({ ...inv, pending_zat: 5000, pending_confirmations: null }, 3), { zat: 5000, have: null, need: 3 });
  assert.deepEqual(pendingInfo({ ...inv, pending_zat: 5000, pending_confirmations: 2 }, undefined), { zat: 5000, have: 2, need: null });

  const result = { result: 'recorded', invoice: 'INV-0001', confirmations: 1, needed: 3, final: false };
  assert.deepEqual(paymentPending(result, null), { have: 1, need: 3 });
  const waiting = { open_invoices: [{ ...inv, pending_zat: 5000, pending_confirmations: 2 }], closed_invoices: [] };
  assert.deepEqual(paymentPending(result, waiting), { have: 2, need: 3 }, 'the depth follows /api/state');
  const done = { open_invoices: [], closed_invoices: [{ ...inv, status: 'paid', pending_zat: 0, pending_confirmations: null }] };
  assert.equal(paymentPending(result, done), null, 'the invoice no longer waits');
  assert.equal(paymentPending({ ...result, confirmations: 3 }, null), null);
  assert.equal(paymentPending({ ...result, final: true }, null), null);
  assert.equal(paymentPending({ result: 'recorded', invoice: 'INV-0001' }, waiting), null, 'an older server sends no depth');
  assert.equal(paymentPending({ result: 'rejected', reason: 'above_tip', confirmations: 0, needed: 3 }, null), null);
  assert.deepEqual(paymentPending({ ...result, result: 'duplicate' }, null), { have: 1, need: 3 });

  for (const lang of ['ru', 'kk', 'en']) {
    const text = t('inv_confirming', lang, { zat: '0.0005', have: 1, need: 3 });
    assert.ok(text.includes('0.0005') && text.includes('1') && text.includes('3') && !text.includes('{'), text);
    assert.ok(!t('res_confirming', lang, { have: 1, need: 3 }).includes('{'));
  }
});

test('a payment the bot lost is sent again while the page still sees it, three times at most', async () => {
  const mine = Number(FIRST_INDEX) + 2;
  const address = `utest1addr${mine}`;
  const invoice = (extra) => ({ number: 'INV-0001', address, amount_zat: 5000, status: 'open', paid_zat: 0, pending_zat: 0,
    pending_confirmations: null, ...extra });
  const server = fakeServer({ tip: 1000, free: 0, invoices: [invoice()] });
  const { scanner } = scannerFor(server, fakeCore([payment(mine, 1000)]), null);
  await scanner.tick();
  assert.equal(server.notes.length, 1, 'found and reported once; the same tick does not report it again');

  server.invoices = [invoice({ status: 'pending', pending_zat: 5000, pending_confirmations: 1 })];
  server.tip = 1001;
  await scanner.tick();
  assert.equal(server.notes.length, 1, 'the bot has it: nothing to repeat');

  // бот отозвал запись (узел ответил ему, что транзакции в блоке нет), а страница платёж по-прежнему видит
  server.invoices = [invoice()];
  for (let i = 0; i < MAX_REQUEUES + 2; i += 1) await scanner.tick();
  assert.equal(server.notes.length, 1 + MAX_REQUEUES, 'reminders are bounded');
  assert.deepEqual(scanner.state.outbox, []);

  // сервер прежней версии (полей pending_zat нет) и счёт с уже засчитанной оплатой повторов не вызывают
  assert.equal(lostByServer(payment(mine, 1000), { open_invoices: [{ number: 'INV-0001', address, status: 'open' }] }), false);
  assert.equal(lostByServer(payment(mine, 1000), { open_invoices: [invoice({ status: 'partial', paid_zat: 100 })] }), false);
  assert.equal(lostByServer(payment(mine, 1000), { open_invoices: [] }), false);
  assert.equal(lostByServer(payment(mine, 1000), { open_invoices: [invoice()] }), true);
});

test('a payment the bot retracted is not shown as recorded', () => {
  const result = { result: 'recorded', invoice: 'INV-0001', confirmations: 1, needed: 3, final: false };
  const inv = { number: 'INV-0001', address: 'utest1a', status: 'open', paid_zat: 0, pending_zat: 0, pending_confirmations: null };
  assert.equal(paymentDropped(result, { open_invoices: [inv] }), true);
  assert.equal(paymentPending(result, { open_invoices: [inv] }), null);
  assert.equal(paymentDropped(result, { open_invoices: [{ ...inv, status: 'pending', pending_zat: 5000, pending_confirmations: 2 }] }), false);
  assert.equal(paymentDropped(result, { open_invoices: [], closed_invoices: [{ ...inv, status: 'paid', paid_zat: 5000 }] }), false);
  assert.equal(paymentDropped({ ...result, final: true }, { open_invoices: [inv] }), false);
  assert.equal(paymentDropped({ ...result, retry: true }, { open_invoices: [inv] }), false);
  assert.equal(paymentDropped({ result: 'ignored', reason: 'unknown_address' }, { open_invoices: [inv] }), false);
  assert.equal(paymentDropped(result, null), false);
  assert.equal(paymentDropped(result, { open_invoices: [{ number: 'INV-0001', status: 'open' }] }), false, 'older server');
  for (const lang of ['ru', 'kk', 'en']) assert.ok(t('res_dropped', lang).length > 3);
});

test('every text key the page uses exists', () => {
  const html = readFileSync(new URL('../web/app/index.html', import.meta.url), 'utf8');
  const app = readFileSync(new URL('../web/app/app.js', import.meta.url), 'utf8');
  const used = new Set();
  for (const m of html.matchAll(/data-i18n(?:-label)?="([a-z0-9_]+)"/g)) used.add(m[1]);
  for (const m of app.matchAll(/\bt\('([a-z0-9_]+)'/g)) used.add(m[1]);
  for (const m of app.matchAll(/'((?:st|chip|res|err|inv|pay)_[a-z0-9_]+)'/g)) used.add(m[1]); // ключи из таблиц
  assert.ok(used.size > 40, `only ${used.size} keys found`);
  for (const key of used) assert.ok(KEYS.includes(key), `text key ${key} is missing in i18n.js`);
  // экраны из app.js есть в разметке
  const views = app.match(/const VIEWS = \[([^\]]+)\]/)[1].match(/[a-z]+/g);
  for (const view of views) assert.ok(html.includes(`id="view-${view}"`), `view ${view} is missing in index.html`);
  for (const id of app.matchAll(/\$\('([a-z-]+)'\)/g)) assert.ok(html.includes(`id="${id[1]}"`), `element #${id[1]} is missing in index.html`);
});

// --- настоящий WebAssembly-модуль и настоящие блоки testnet ---------------------------------------

const local = new URL('../web/core/.local/', import.meta.url);
const pkg = new URL('../web/core/pkg/', import.meta.url);
const haveReal = existsSync(new URL('ufvk.txt', local)) && existsSync(new URL('zeelance_core_bg.wasm', pkg));

test('real module finds the real testnet payment and reports only it', { skip: !haveReal && 'needs web/core/pkg and web/core/.local' }, async () => {
  const glue = await import(new URL('zeelance_core.js', pkg));
  glue.initSync({ module: readFileSync(new URL('zeelance_core_bg.wasm', pkg)) });
  const key = readFileSync(new URL('ufvk.txt', local), 'utf8').trim();
  const fixture = readFileSync(new URL('../web/core/fixtures/blocks-4765570-4765580.bin', import.meta.url));
  const address = 'utest1jgkpaj90fc222mn08ct46gp69ehg7exuz4fpnhlm03uv3zldpyzfz9wh4pcvxwdqxhdy4e3g52n0t3k5mn288gjnejgcgg0au5u0jnxn';
  const requests = [];
  const posted = [];
  const fetchFn = async (url, options = {}) => {
    requests.push(`${url} ${JSON.stringify(options.headers || {})} ${options.body ?? ''}`);
    const json = (body) => new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
    if (url === '/api/state') {
      return json({ user: 1, mode: 'private', lang: 'ru', network: 'test', free_addresses: 30, tip: 4765580,
        open_invoices: [{ number: 'INV-0001', address, amount_zat: 96196, status: 'open' }], closed_invoices: [] });
    }
    if (url.startsWith('/api/blocks')) {
      assert.equal(url, '/api/blocks?start=4765570&end=4765580');
      return new Response(fixture, { headers: { 'Content-Type': 'application/octet-stream' } });
    }
    if (url === '/api/notes') {
      const { notes } = JSON.parse(options.body);
      posted.push(...notes);
      return json({ results: notes.map(() => ({ result: 'recorded' })) });
    }
    throw new Error(`unexpected request ${url}`);
  };
  const state = { ...newState(), lastScanned: 4765579 };
  const scanner = createScanner({ core: glue, fetch: fetchFn, key, network: 'test', token: TOKEN, state });
  await scanner.tick();
  assert.equal(posted.length, 1);
  assert.equal(posted[0].txid, '47af71e7a4e4d705308e02626be95ea17ee995d73b30cd54f9a874ad1ce4bfd3');
  assert.deepEqual([posted[0].height, posted[0].value, posted[0].address, posted[0].scope], [4765575, 96196, address, 'external']);
  assert.ok(requests.every((r) => !r.includes(key) && !r.includes(key.slice(0, 40))), 'the key must not appear in any request');
  assert.equal(classifyKey(key, 'test'), 'ok');
});

test('real module answers malformed blocks with an error, not a trap, and keeps working', { skip: !haveReal && 'needs web/core/pkg and web/core/.local' }, async () => {
  const glue = await import(new URL('zeelance_core.js', pkg));
  glue.initSync({ module: readFileSync(new URL('zeelance_core_bg.wasm', pkg)) });
  const key = readFileSync(new URL('ufvk.txt', local), 'utf8').trim();
  const fixture = readFileSync(new URL('../web/core/fixtures/blocks-4765570-4765580.bin', import.meta.url));
  let body = fixture;
  const posted = [];
  const fetchFn = async (url, options = {}) => {
    const json = (data) => new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } });
    if (url === '/api/state') {
      return json({ user: 'u1', mode: 'private', lang: 'ru', network: 'test', free_addresses: 30, tip: 4765580, min_confirmations: 3,
        scan_from: 4765570, open_invoices: [], closed_invoices: [] });
    }
    if (url.startsWith('/api/blocks')) return new Response(body, { headers: { 'Content-Type': 'application/octet-stream' } });
    if (url === '/api/notes') {
      posted.push(...JSON.parse(options.body).notes);
      return json({ results: JSON.parse(options.body).notes.map(() => ({ result: 'recorded', confirmations: 6, needed: 3 })) });
    }
    throw new Error(`unexpected request ${url}`);
  };
  // адрес счёта страница узнаёт по своему диапазону индексов
  const state = { ...newState(), ranges: [['4615089058', '4615089059']] };
  const scanner = createScanner({ core: glue, fetch: fetchFn, key, network: 'test', token: TOKEN, state });

  // то, что раньше роняло модуль: один нулевой байт, обрезанная пачка, страница ошибки вместо блоков
  for (const [bad, message] of [
    [new Uint8Array([0]), 'core: compact block hash must be 32 bytes'],
    [fixture.subarray(0, fixture.length - 9), 'core: cannot decode a compact block of the batch'],
    [new TextEncoder().encode('<!doctype html><html><body>Bad gateway</body></html>'), 'core: cannot decode a compact block of the batch'],
  ]) {
    body = bad;
    for (let i = 0; i < 5; i += 1) {
      await assert.rejects(scanner.tick(), (e) => e instanceof ScanError && e.code === message && !e.message.includes(key.slice(0, 24)), message);
    }
  }
  assert.equal(scanner.state.lastScanned, null);

  body = fixture; // первый запуск с scan_from: тот же экземпляр модуля находит настоящий платёж
  await scanner.tick();
  assert.equal(posted.length, 1);
  assert.deepEqual([posted[0].txid, posted[0].pool, posted[0].height], ['47af71e7a4e4d705308e02626be95ea17ee995d73b30cd54f9a874ad1ce4bfd3', 'ironwood', 4765575]);
  assert.equal(scanner.state.sent[`${posted[0].txid}:ironwood:0:4765575`], 4765575);
  assert.deepEqual([scanner.state.scanStart, scanner.state.lastScanned], [4765570, 4765580]);
});
