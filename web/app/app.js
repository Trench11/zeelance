// Интерфейс страницы приватного режима. Ключ просмотра хранится в localStorage этого браузера
// и передаётся только в Web Worker (worker.js). В сеть, в адрес страницы и в логи он не попадает.

import { LANGS, LOCALES, pickLang, t } from './i18n.js';
import { classifyKey, linkDecision, paymentDropped, paymentPending, pendingInfo, scanFrom, trapAction, ufvkPrefix } from './scanner.js';

const $ = (id) => document.getElementById(id);
const VIEWS = ['loading', 'intro', 'expired', 'switch', 'offline', 'unsupported', 'key', 'main'];
const STORE_KEYS = ['token', 'lang', 'key', 'user', 'scan'];
const RESTART_DELAY_MS = 30_000; // после сбоя модуля новый воркер начинает со следующего тика

// localStorage; если он недоступен (строгий приватный режим браузера) — память вкладки
const memory = new Map();
const store = {
  get(name) {
    try {
      return localStorage.getItem(`zl.${name}`);
    } catch {
      return memory.get(name) ?? null;
    }
  },
  set(name, value) {
    try {
      localStorage.setItem(`zl.${name}`, value);
    } catch {
      memory.set(name, value);
    }
  },
  del(name) {
    try {
      localStorage.removeItem(`zl.${name}`);
    } catch {
      memory.delete(name);
    }
  },
};

let lang = 'ru';
let network = 'test';
let worker = null;
let releaseLock = null;
let pendingKey = null; // ключ на проверке: ещё не сохранён
let view = 'loading';
let scanning = false; // воркеру отдан ключ, он проверяет блоки
let restarts = 0; // сколько раз подряд воркер перезапущен после сбоя модуля
let bootSeq = 0; // номер запуска: ответ, пришедший к прежнему запуску, не применяем
let pendingLink = null; // ссылка, которую не удалось проверить из-за связи: «Повторить» проверит её снова
let pendingSwitch = null; // { token, user } — годная ссылка другого аккаунта, ждём решения пользователя
let linkStale = false; // открыли ссылку, которую сервер не принял

const session = {
  status: 'starting', // starting | scanning | synced | offline | other_tab | restarting | failed
  state: null, // последний ответ /api/state
  scanned: null,
  tip: null,
  from: null, // с какого блока началась текущая проверка (для полосы прогресса)
  lastCheck: null,
  errorCode: null,
  payments: [], // найдено в этом сеансе
};

// --- мелочи ---------------------------------------------------------------------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text; // только textContent: описания счетов пишет пользователь
  return node;
}

const fmtInt = (n) => new Intl.NumberFormat(LOCALES[lang] === 'kk-KZ' ? 'ru-RU' : LOCALES[lang]).format(n);

function fmtZec(zat) {
  const text = (zat / 1e8).toFixed(8).replace(/0+$/, '').replace(/\.$/, '');
  return text || '0';
}

function show(name) {
  view = name;
  for (const v of VIEWS) $(`view-${v}`).hidden = v !== name;
}

// --- тексты ---------------------------------------------------------------------

function applyTexts() {
  document.documentElement.lang = lang;
  document.title = `Zeelance · ${t('brand_sub', lang)}`;
  for (const node of document.querySelectorAll('[data-i18n]')) node.textContent = t(node.dataset.i18n, lang);
  for (const node of document.querySelectorAll('[data-i18n-label]')) node.setAttribute('aria-label', t(node.dataset.i18nLabel, lang));
  for (const button of document.querySelectorAll('[data-lang]')) button.setAttribute('aria-pressed', String(button.dataset.lang === lang));
  $('key-text').textContent = t('key_text', lang, { prefix: ufvkPrefix(network) });
  $('key-input').placeholder = `${ufvkPrefix(network)}…`;
  renderMain();
}

// --- экран «подключено» ----------------------------------------------------------

const STATUS_CHIP = {
  starting: ['chip-open', 'st_starting'],
  scanning: ['chip-open', 'st_scanning'],
  synced: ['chip-paid', 'st_synced'],
  offline: ['chip-partial', 'st_offline'],
  other_tab: ['chip-expired', 'st_other_tab'],
  restarting: ['chip-partial', 'st_restarting'],
  failed: ['chip-danger', 'st_failed'],
};

const STATUS_ERROR = { offline: 'err_generic', restarting: 'err_trap_retry', failed: 'err_trap' };

function invoiceChip(inv) {
  if (inv.status === 'paid' || inv.status === 'overpaid') {
    if (inv.late) return ['chip-late', 'chip_late'];
    return ['chip-paid', inv.status === 'overpaid' ? 'chip_overpaid' : 'chip_paid'];
  }
  if (inv.status === 'partial') return ['chip-partial', 'chip_partial'];
  if (inv.status === 'expired') return ['chip-expired', 'chip_expired'];
  return ['chip-open', inv.status === 'pending' ? 'chip_pending' : 'chip_open'];
}

function renderStatus() {
  const [chipClass, chipText] = STATUS_CHIP[session.status];
  const chip = $('scan-chip');
  chip.className = `chip ${chipClass}`;
  chip.textContent = t(chipText, lang);

  $('scan-height').textContent = session.scanned == null ? '—' : fmtInt(session.scanned);
  $('scan-of').textContent = session.tip == null ? '' : t('scan_of', lang, { tip: fmtInt(session.tip) });
  let percent = 0;
  if (session.scanned != null && session.tip != null) {
    const from = Math.min(session.from ?? session.scanned, session.tip);
    percent = session.tip <= from ? 100 : Math.round(((session.scanned - from) / (session.tip - from)) * 100);
  }
  $('scan-bar').value = Math.max(0, Math.min(100, percent));

  const error = $('scan-error');
  const errorText = STATUS_ERROR[session.status];
  error.hidden = !errorText;
  error.textContent = errorText ? t(session.status === 'offline' && session.errorCode === 'node_unavailable' ? 'err_node' : errorText, lang) : '';

  $('last-check').textContent = session.lastCheck ? session.lastCheck.toLocaleTimeString(LOCALES[lang]) : '—';
  $('free-addresses').textContent = session.state ? fmtInt(session.state.free_addresses) : '—';
}

function renderInvoices() {
  const list = $('invoices');
  const invoices = session.state ? [...session.state.open_invoices, ...session.state.closed_invoices] : [];
  list.replaceChildren();
  for (const inv of invoices) {
    const row = el('li', 'row');
    const head = el('div', 'row-line');
    const title = el('span', 'row-title', inv.number);
    let [chipClass, chipText] = invoiceChip(inv);
    // оплата найдена, но ещё не набрала подтверждений (поля присылает только новый сервер)
    const pending = pendingInfo(inv, session.state.min_confirmations);
    if (pending && inv.status !== 'paid' && inv.status !== 'overpaid') [chipClass, chipText] = ['chip-open', 'chip_confirming'];
    head.append(title, el('span', `chip ${chipClass}`, t(chipText, lang)), el('span', 'row-amount', `${fmtInt(inv.amount_kzt)} ₸`));
    const sub = el('div', 'row-line');
    let detail = inv.description;
    if (pending) {
      detail = pending.have != null && pending.need != null
        ? t('inv_confirming', lang, { zat: fmtZec(pending.zat), have: pending.have, need: pending.need })
        : t('inv_confirming_wait', lang, { zat: fmtZec(pending.zat) });
    } else if (inv.status === 'partial') {
      detail = t('inv_received', lang, { paid: fmtZec(inv.paid_zat), total: fmtZec(inv.amount_zat) });
    }
    sub.append(el('span', 'row-sub', detail), el('span', 'row-sub mono', `${fmtZec(inv.amount_zat)} ZEC`));
    row.append(head, sub);
    list.append(row);
  }
  $('invoices-empty').hidden = invoices.length > 0;
}

const RESULT_CHIP = {
  recorded: ['chip-paid', 'res_recorded'],
  duplicate: ['chip-expired', 'res_duplicate'],
  rejected: ['chip-danger', 'res_rejected'],
  ignored: ['chip-expired', 'res_ignored'],
};

function renderPayments() {
  const list = $('payments');
  list.replaceChildren();
  for (const { note, result } of session.payments) {
    const row = el('li', 'row');
    const head = el('div', 'row-line');
    let [chipClass, chipText] = RESULT_CHIP[result.result] || RESULT_CHIP.rejected;
    let chipVars;
    const waiting = paymentPending(result, session.state);
    if (result.retry) {
      [chipClass, chipText] = ['chip-partial', 'res_retry']; // бот временно отказал: платёж уйдёт ещё раз
    } else if (waiting) {
      [chipClass, chipText, chipVars] = ['chip-open', 'res_confirming', waiting];
    } else if (paymentDropped(result, session.state)) {
      [chipClass, chipText] = ['chip-danger', 'res_dropped']; // бот отозвал запись: блок выпал из цепочки
    }
    head.append(el('span', 'row-title', `+${fmtZec(note.value)} ZEC`), el('span', `chip ${chipClass}`, t(chipText, lang, chipVars)),
      el('span', 'row-amount', result.invoice || t('pay_no_invoice', lang)));
    const sub = el('div', 'row-line');
    sub.append(el('span', 'row-sub', t('pay_block', lang, { height: fmtInt(note.height) })),
      el('span', 'row-sub mono', `${note.txid.slice(0, 8)}…${note.txid.slice(-6)}`));
    row.append(head, sub);
    list.append(row);
  }
  $('payments-empty').hidden = session.payments.length > 0;
}

function renderMain() {
  const badge = $('network');
  badge.hidden = view === 'loading' || view === 'intro';
  badge.textContent = t(network === 'main' ? 'net_main' : 'net_test', lang);
  renderStatus();
  renderInvoices();
  renderPayments();
}

// --- сообщения от Web Worker -------------------------------------------------------

function onWorkerMessage({ data }) {
  switch (data.type) {
    case 'fatal':
      show('offline'); // модуль проверки не загрузился
      break;
    case 'key_ok':
      if (pendingKey) {
        store.set('key', pendingKey); // сохраняем только проверенный ключ
        pendingKey = null;
        $('key-input').value = '';
        setKeyBusy(false);
        connect();
      }
      break;
    case 'key_bad':
      pendingKey = null;
      setKeyBusy(false);
      keyError('err_key_invalid');
      break;
    case 'save':
      store.set('scan', JSON.stringify(data.state));
      break;
    case 'state':
      session.state = data.state;
      if (session.from == null && data.state.tip != null) {
        session.from = session.scanned ?? scanFrom({ lastScanned: null }, data.state);
        session.tip = data.state.tip;
      }
      renderMain();
      break;
    case 'pool':
      if (session.state) session.state.free_addresses = data.free;
      renderStatus();
      break;
    case 'progress':
      session.scanned = data.scanned;
      session.tip = data.tip;
      session.status = data.scanned < data.tip ? 'scanning' : session.status;
      renderStatus();
      break;
    case 'note':
      // индекс выхода считается внутри пула, поэтому платёж — это txid + пул + индекс
      session.payments = session.payments.filter((p) => !(p.note.txid === data.note.txid && p.note.pool === data.note.pool
        && p.note.output_index === data.note.output_index));
      session.payments.unshift({ note: data.note, result: data.result });
      renderPayments();
      break;
    case 'idle':
      session.scanned = data.scanned;
      session.tip = data.tip;
      session.errorCode = null;
      if (data.limited) {
        session.status = 'scanning'; // сервер попросил не частить: это не ошибка, продолжим со следующего тика
      } else {
        session.status = 'synced';
        session.from = null;
        session.lastCheck = new Date();
        restarts = 0; // модуль отработал проверку целиком
      }
      renderStatus();
      break;
    case 'trap':
      onTrap();
      break;
    case 'error':
      if (data.code === 'unauthorized') {
        stopWorker();
        store.del('token');
        showExpired();
      } else {
        session.status = 'offline';
        session.errorCode = data.code;
        session.from = null;
        renderStatus();
      }
      break;
    default:
  }
}

function startWorker() {
  if (worker) return;
  worker = new Worker('worker.js', { type: 'module' });
  worker.onmessage = onWorkerMessage;
  worker.onerror = () => show('unsupported'); // модульные воркеры не поддерживаются или скрипт не загрузился
}

function postStart(delayMs = 0) {
  scanning = true;
  worker.postMessage({ type: 'start', key: store.get('key'), token: store.get('token'), network, state: loadScan(), delayMs });
}

// WebAssembly-модуль упал. Его экземпляр больше не годится, а init() второй раз ничего не делает,
// поэтому воркер завершаем и создаём новый; проверка продолжится со следующего тика с сохранённого
// места. Блокировку вкладки не отпускаем. После трёх перезапусков подряд останавливаемся и говорим об этом.
function onTrap() {
  if (worker) worker.terminate();
  worker = null;
  if (pendingKey) {
    pendingKey = null;
    setKeyBusy(false);
    keyError('err_key_invalid');
  }
  if (trapAction(restarts) === 'give_up') {
    scanning = false;
    if (view === 'main') {
      session.status = 'failed';
      session.errorCode = 'wasm_trap';
      session.from = null;
      renderStatus();
    } else {
      show('unsupported');
    }
    return;
  }
  restarts += 1;
  startWorker();
  if (!scanning) return;
  session.status = 'restarting';
  session.errorCode = 'wasm_trap';
  session.from = null;
  renderStatus();
  postStart(RESTART_DELAY_MS);
}

function stopWorker() {
  scanning = false;
  if (worker) {
    worker.postMessage({ type: 'stop' });
    worker.terminate();
    worker = null;
  }
  if (releaseLock) {
    releaseLock();
    releaseLock = null;
  }
}

function loadScan() {
  try {
    return JSON.parse(store.get('scan'));
  } catch {
    return null;
  }
}

// Ключ есть: показываем состояние и запускаем проверку блоков. Проверяет только одна вкладка.
function connect() {
  const saved = loadScan();
  session.status = 'starting';
  session.scanned = saved && saved.lastScanned != null ? saved.lastScanned : null;
  show('main');
  renderMain();
  const begin = () => {
    session.status = 'starting';
    renderStatus();
    postStart();
  };
  if (!navigator.locks) {
    begin();
    return;
  }
  const waiting = setTimeout(() => {
    session.status = 'other_tab';
    renderStatus();
  }, 400);
  navigator.locks.request('zeelance-scanner', () => {
    clearTimeout(waiting);
    if (!worker) return undefined;
    begin();
    return new Promise((resolve) => {
      releaseLock = resolve; // держим блокировку, пока вкладка открыта
    });
  });
}

// --- экраны без ключа ---------------------------------------------------------------

function showExpired() {
  $('expired-key').hidden = !store.get('key');
  show('expired');
  renderMain();
}

function keyError(code) {
  const node = $('key-error');
  node.hidden = !code;
  node.textContent = code ? t(code, lang, { prefix: ufvkPrefix(network) }) : '';
  node.dataset.code = code || '';
}

function setKeyBusy(busy) {
  $('key-submit').disabled = busy;
  $('key-input').readOnly = busy;
  $('key-submit').textContent = t(busy ? 'key_checking' : 'key_submit', lang);
}

function onKeySubmit(event) {
  event.preventDefault();
  const input = $('key-input');
  const verdict = classifyKey(input.value, network);
  if (verdict === 'secret') input.value = ''; // секрет не должен оставаться даже в поле ввода
  if (verdict !== 'ok') {
    keyError({ empty: 'err_key_empty', secret: 'err_secret', not_ufvk: 'err_not_ufvk' }[verdict]);
    return;
  }
  keyError(null);
  pendingKey = input.value.trim();
  setKeyBusy(true);
  worker.postMessage({ type: 'check', key: pendingKey, network }); // окончательная проверка — в WebAssembly, на устройстве
}

function resetSession() {
  pendingKey = null;
  restarts = 0;
  Object.assign(session, { status: 'starting', state: null, scanned: null, tip: null, from: null, lastCheck: null, errorCode: null, payments: [] });
}

function forget() {
  bootSeq += 1; // ответ на незавершённый запрос к серверу уже не нужен
  stopWorker();
  for (const name of STORE_KEYS) store.del(name);
  memory.clear();
  pendingLink = null;
  pendingSwitch = null;
  linkStale = false;
  $('link-stale').hidden = true;
  resetSession();
  $('key-input').value = '';
  $('forget-confirm').hidden = true;
  $('forget').hidden = false;
  $('forgot-done').hidden = false;
  show('intro');
  renderMain();
}

// --- запуск ---------------------------------------------------------------------------

// Ссылка бота: /#t=<токен>&lang=<язык>. Фрагмент браузер на сервер не отправляет;
// прочитав, сразу убираем его из адресной строки и истории.
function readFragment() {
  const params = new URLSearchParams(location.hash.slice(1));
  if (location.hash) history.replaceState(null, '', location.pathname);
  const token = params.get('t');
  return { token: token && /^[A-Za-z0-9_-]{20,200}$/.test(token) ? token : null, lang: params.get('lang') };
}

async function fetchState(token) {
  const resp = await fetch('/api/state', {
    headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer',
  });
  if (!resp.ok) throw Object.assign(new Error('state'), { status: resp.status });
  return resp.json();
}

// Проверка токена из ссылки до того, как он что-либо заменит. Ответ — для linkDecision.
async function checkLink(token) {
  try {
    return { ok: true, user: String((await fetchState(token)).user) };
  } catch (e) {
    return { ok: false, status: e.status || 0 };
  }
}

// Запуск страницы и обработка ссылки бота (при открытии и когда ссылку открыли в уже открытой вкладке).
// Токен из ссылки сначала проверяется запросом и только потом заменяет сохранённый: подделанная или
// устаревшая ссылка не обрывает сеанс, а ссылка другого аккаунта не стирает ключ без согласия.
async function start(link) {
  const seq = ++bootSeq;
  pendingLink = null;
  pendingSwitch = null;
  lang = pickLang(link.lang, store.get('lang'), navigator.language);
  if (link.lang) store.set('lang', lang);
  applyTexts();

  if (!window.Worker || !window.WebAssembly || typeof BigInt !== 'function') {
    show('unsupported');
    return;
  }

  const stored = { storedToken: store.get('token'), storedUser: store.get('user'), hasKey: Boolean(store.get('key')) };
  let decision = linkDecision({ ...stored, linkToken: link.token });
  if (decision === 'check') {
    // пока ссылка проверяется, уже идущая проверка блоков (если она есть) продолжается
    const check = await checkLink(link.token);
    if (seq !== bootSeq) return;
    decision = linkDecision({ ...stored, linkToken: link.token, check });
    if (decision === 'accept') {
      // тот же аккаунт (или в браузере ничего не было): новый токен вместо прежнего, ключ остаётся
      if (stored.storedUser !== check.user) store.del('scan');
      store.set('user', check.user);
      store.set('token', link.token);
      linkStale = false;
    } else if (decision === 'confirm') {
      stopWorker(); // до ответа пользователя ничего не проверяем и никуда не ходим
      linkStale = false; // эта ссылка годная: заметка о прежней, негодной, больше не к месту
      $('link-stale').hidden = true;
      pendingSwitch = { token: link.token, user: check.user };
      show('switch');
      renderMain();
      return;
    } else if (decision === 'offline') {
      stopWorker();
      pendingLink = link; // сохранённый сеанс не тронут; «Повторить» проверит ссылку ещё раз
      show('offline');
      renderMain();
      return;
    } else if (decision === 'expired') {
      stopWorker();
      showExpired();
      return;
    } else if (decision === 'stale') {
      linkStale = true; // сервер ссылку не принял: работаем по сохранённой и говорим об этом
      $('link-stale').hidden = false;
      if (worker) return; // вкладка уже работает по сохранённой ссылке: её не трогаем
    }
  }
  $('link-stale').hidden = !linkStale;

  // дальше — с токеном, который лежит в браузере
  stopWorker();
  resetSession();
  show('loading');
  renderMain();
  const token = store.get('token');
  if (!token) {
    show('intro');
    return;
  }
  let state;
  try {
    state = await fetchState(token);
  } catch (e) {
    if (seq !== bootSeq) return;
    if (e.status === 401) {
      store.del('token');
      showExpired();
    } else {
      show('offline');
      renderMain();
    }
    return;
  }
  if (seq !== bootSeq) return;
  // Токен тот же, значит и аккаунт тот же: ключ не трогаем. Сервер мог сменить вид идентификатора
  // (раньше это был номер Telegram, теперь непрозрачная строка), поэтому просто запоминаем новый.
  store.set('user', String(state.user));
  network = state.network;
  if (!link.lang && !store.get('lang')) lang = pickLang(state.lang);
  session.state = state;
  session.tip = state.tip;
  applyTexts();

  startWorker();
  if (store.get('key')) connect();
  else show('key');
  renderMain();
}

// Пользователь согласился перейти на другой аккаунт: ключ и ход проверки прежнего аккаунта удаляем.
function switchAccount() {
  const next = pendingSwitch;
  if (!next) return;
  stopWorker();
  store.del('key');
  store.del('scan');
  store.set('user', next.user);
  store.set('token', next.token);
  linkStale = false;
  start({ token: null, lang: null });
}

for (const button of document.querySelectorAll('[data-lang]')) {
  button.addEventListener('click', () => {
    if (!LANGS.includes(button.dataset.lang)) return;
    lang = button.dataset.lang;
    store.set('lang', lang);
    applyTexts();
    if (!$('key-error').hidden) keyError($('key-error').dataset.code);
    setKeyBusy($('key-submit').disabled);
  });
}
$('key-form').addEventListener('submit', onKeySubmit);
$('retry').addEventListener('click', () => {
  if (pendingLink) start(pendingLink); // ссылку ещё не удалось проверить: пробуем её же
  else location.reload();
});
$('switch-yes').addEventListener('click', switchAccount);
$('switch-no').addEventListener('click', () => start({ token: null, lang: null })); // всё остаётся как было
$('forget').addEventListener('click', () => {
  $('forget').hidden = true;
  $('forget-confirm').hidden = false;
});
$('forget-no').addEventListener('click', () => {
  $('forget').hidden = false;
  $('forget-confirm').hidden = true;
});
$('forget-yes').addEventListener('click', forget);

// вернулись на вкладку или появилась сеть — проверяем сразу, не дожидаясь таймера
const wake = () => {
  if (worker && view === 'main' && !document.hidden) worker.postMessage({ type: 'wake' });
};
document.addEventListener('visibilitychange', wake);
window.addEventListener('online', wake);
// ссылку бота открыли в уже открытой вкладке: страница не перезагружается, меняется только фрагмент
window.addEventListener('hashchange', () => {
  const fragment = readFragment();
  if (fragment.token) start(fragment); // тот же путь, что при открытии: сначала проверка, потом замена
});
// в другой вкладке ключ забыли или ссылку сменили — эта вкладка не должна работать по-старому
window.addEventListener('storage', (event) => {
  if (event.key === null || event.key === 'zl.key' || event.key === 'zl.token') location.reload();
});

start(readFragment());
