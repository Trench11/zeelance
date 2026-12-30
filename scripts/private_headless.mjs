// Страница приватного режима без браузера: тот же web/app/scanner.js и тот же .wasm под Node.js.
// Нужна для сквозной проверки (scripts/e2e_private.py). Ключ читается из файла и нигде не печатается.
//
// Переменные окружения: ZL_BASE (адрес сервера бота), ZL_TOKEN (токен страницы), ZL_KEY_FILE (файл с ключом
// просмотра), ZL_NETWORK (test), ZL_INTERVAL_MS (пауза между проверками).

import { readFileSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';

import { createScanner, pendingInfo } from '../web/app/scanner.js';

const pkg = new URL('../web/core/pkg/', import.meta.url);
const core = await import(new URL('zeelance_core.js', pkg));
core.initSync({ module: readFileSync(new URL('zeelance_core_bg.wasm', pkg)) });

const key = readFileSync(process.env.ZL_KEY_FILE, 'utf8').trim();
const interval = Number(process.env.ZL_INTERVAL_MS || 10_000);

function print(event) {
  const line = JSON.stringify(event);
  if (line.includes(key)) throw new Error('refusing to print the key');
  console.log(line);
}

// в журнал — только суть события
function brief(e) {
  if (e.type === 'state') {
    const out = { type: 'state', mode: e.state.mode, free_addresses: e.state.free_addresses, tip: e.state.tip,
      open_invoices: e.state.open_invoices.map((i) => `${i.number}:${i.status}`),
      closed_invoices: e.state.closed_invoices.map((i) => `${i.number}:${i.status}`) };
    // оплата найдена и набирает подтверждения: «счёт:глубина/нужно» (поля есть только у нового сервера)
    const pending = [...e.state.open_invoices, ...e.state.closed_invoices].flatMap((i) => {
      const p = pendingInfo(i, e.state.min_confirmations);
      return p ? [`${i.number}:${p.have ?? '?'}/${p.need ?? '?'}`] : [];
    });
    if (pending.length) out.pending = pending;
    if (e.state.scan_from != null) out.scan_from = e.state.scan_from;
    return out;
  }
  if (e.type === 'note') {
    return { type: 'note', txid: e.note.txid, height: e.note.height, value: e.note.value, result: e.result };
  }
  return e;
}

const scanner = createScanner({
  core,
  fetch,
  key,
  network: process.env.ZL_NETWORK || 'test',
  token: process.env.ZL_TOKEN,
  baseUrl: process.env.ZL_BASE,
  state: null,
  onEvent: (e) => print(brief(e)),
});

print({ type: 'started', core: core.core_version(), node: process.version });
for (;;) {
  try {
    await scanner.tick();
  } catch (e) {
    print({ type: 'error', code: e && e.code ? e.code : 'unknown' });
    if (e && e.code === 'unauthorized') process.exit(2);
    if (e && e.code === 'wasm_trap') process.exit(3); // экземпляр модуля испорчен: в браузере страница заменила бы воркер
  }
  await sleep(interval);
}
