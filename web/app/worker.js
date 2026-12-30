// Web Worker: вся работа с ключом и WebAssembly идёт здесь, а не в потоке интерфейса.
// Страница присылает ключ сообщением (в памяти, в пределах того же origin); в сеть он не уходит.
//
// Если модуль упал (WebAssembly.RuntimeError), его экземпляр больше непригоден, а повторный init()
// ничего не делает. Тогда воркер сообщает странице { type: 'trap' } и замолкает: страница завершает
// его и создаёт новый (см. onTrap в app.js). Вместе с воркером уходит и память модуля с копией ключа.

import init, { derive_addresses, scan_blocks, core_version } from '/pkg/zeelance_core.js';
import { createScanner, isTrap } from './scanner.js';

const INTERVAL_MS = 30_000;
const core = { derive_addresses, scan_blocks };

let scanner = null;
let timer = null;
let running = false;
let wakeRequested = false;
let dead = false; // модуль упал: этот воркер больше ничего не считает

const ready = init().then(
  () => postMessage({ type: 'ready', version: core_version() }),
  () => {
    postMessage({ type: 'fatal', code: 'wasm' });
    throw new Error('wasm');
  },
);

function trapped(during) {
  dead = true;
  scanner = null;
  clearTimeout(timer);
  postMessage({ type: 'trap', during });
}

async function run() {
  if (!scanner || dead) return;
  if (running) {
    wakeRequested = true; // проверка уже идёт — повторим сразу после неё
    return;
  }
  clearTimeout(timer);
  running = true;
  const current = scanner;
  try {
    await current.tick();
  } catch (e) {
    const code = e && e.code ? e.code : 'unknown';
    if (code === 'wasm_trap' || isTrap(e)) {
      trapped('scan');
      return;
    }
    postMessage({ type: 'error', code });
    if (code === 'unauthorized') scanner = null; // ссылка отозвана: дальше не стучимся
  } finally {
    running = false;
  }
  const again = wakeRequested || scanner !== current; // просили проверить ещё раз или пришёл новый ключ
  wakeRequested = false;
  if (scanner) timer = setTimeout(run, again ? 0 : INTERVAL_MS);
}

self.onmessage = async ({ data }) => {
  try {
    await ready;
  } catch {
    return;
  }
  if (dead) return;
  if (data.type === 'check') {
    // Проверка ключа перед сохранением: выводим один адрес. Ничего никуда не отправляется.
    try {
      derive_addresses(data.key, data.network, '0', 1);
      postMessage({ type: 'key_ok' });
    } catch (e) {
      if (isTrap(e)) trapped('check');
      else postMessage({ type: 'key_bad' });
    }
  } else if (data.type === 'start') {
    scanner = createScanner({
      core,
      fetch: (url, options) => fetch(url, { ...options, credentials: 'omit', referrerPolicy: 'no-referrer' }),
      key: data.key,
      network: data.network,
      token: data.token,
      state: data.state,
      onEvent: (event) => postMessage(event),
      save: (state) => postMessage({ type: 'save', state }),
    });
    // После перезапуска из-за сбоя модуля первая проверка идёт не сразу, а со следующего тика:
    // иначе тот же блок уронил бы новый воркер тут же.
    if (data.delayMs > 0) {
      clearTimeout(timer);
      timer = setTimeout(run, data.delayMs);
    } else {
      run();
    }
  } else if (data.type === 'wake') {
    run();
  } else if (data.type === 'stop') {
    scanner = null;
    clearTimeout(timer);
  }
};
