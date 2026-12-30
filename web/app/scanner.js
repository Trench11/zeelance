// Логика приватного режима без DOM: одинаково работает в Web Worker и в Node.js.
//
// Ключ просмотра живёт только в замыкании createScanner и передаётся только в функции
// WebAssembly-модуля (derive_addresses, scan_blocks). В запросы, адреса и тексты ошибок он не попадает.
//
// Один «тик»:
//   1. спросить у бота состояние (свободные адреса, открытые счета, высота сети);
//   2. если свободных адресов мало — вывести новые из ключа и отдать боту;
//   3. скачать новые компактные блоки (и последние 10 заново — на случай реорганизации цепочки),
//      расшифровать их ключом на устройстве;
//   4. сообщить боту только платежи на адреса счетов.
//
// Чему верить. Найденный платёж настолько же правдив, насколько правдив источник блоков: модуль
// проверяет, что запись расшифровалась ключом, но не проверяет доказательства и заголовки блоков.
// Бот сверяет только то, что транзакция есть в блоке; сумму и получателя он берёт у страницы.
//
// Внизу файла — чистые функции для интерфейса (ссылка бота, подтверждения, перезапуск воркера):
// они лежат здесь, чтобы их можно было проверить тестом без браузера.

// zcash-devtool берёт индекс адреса из часов: unix-время + это число. Берём ту же схему,
// чтобы адреса страницы и адреса обычного режима шли в одном ряду.
export const DIVERSIFIER_OFFSET = 2817325936n;
export const POOL_TARGET = 30; // столько свободных адресов держим у бота
export const POOL_LOW = 10; // пополняем, когда их меньше
export const FIRST_LOOKBACK = 5; // первый запуск без открытых счетов: с какого блока до вершины начать
export const RESCAN_BLOCKS = 10; // сколько последних блоков проверять заново каждый раз
export const BATCH_BLOCKS = 500; // блоков за один запрос
export const MAX_BATCH_BYTES = 8 * 1024 * 1024; // больше модуль не примет (MAX_BATCH_BYTES в web/core/src/lib.rs)
export const MAX_NOTE_ATTEMPTS = 20; // столько раз подряд бот может временно отказать по одному платежу
export const SENT_KEEP_BLOCKS = 200; // дольше помнить отправленное незачем: так далеко назад не возвращаемся
export const MAX_WORKER_RESTARTS = 3; // столько раз подряд перезапускаем модуль после сбоя
export const MAX_REQUEUES = 3; // столько раз напоминаем боту о платеже, запись о котором у него пропала
const NOTES_PER_POST = 50;

export class ScanError extends Error {
  constructor(code, status = 0) {
    super(code);
    this.code = code; // короткий код для интерфейса: unauthorized, network, node_unavailable, wasm_trap…
    this.status = status;
  }
}

export function newState() {
  return {
    v: 1,
    nextIndex: null, // следующий индекс адреса (десятичная строка)
    ranges: [], // [[с, до)] — индексы адресов, которые эта страница отдала боту
    lastScanned: null, // последний проверенный блок
    scanStart: null, // с какого блока цепочка проверена без пропусков (до lastScanned)
    outbox: [], // найденные платежи, по которым бот ещё не дал окончательного ответа
    sent: {}, // 'txid:пул:индекс:высота' -> высота; чтобы не слать одно и то же
    tries: {}, // тот же ключ -> { n: сколько раз бот временно отказал, tip: вершина при первом отказе }
    again: {}, // тот же ключ -> { n: сколько раз платёж отправлен боту повторно, height }
  };
}

// Индекс выхода считается внутри пула: в одной транзакции бывает выход 0 и в orchard, и в ironwood.
export const noteKey = (n) => `${n.txid}:${n.pool}:${n.output_index}:${n.height}`;

// Сбой WebAssembly-модуля (паника в Rust, нехватка памяти, переполнение стека). После него экземпляр
// модуля непригоден, повторный init() ничего не делает: помогает только новый Worker.
export function isTrap(e) {
  return (typeof WebAssembly !== 'undefined' && e instanceof WebAssembly.RuntimeError) || e instanceof RangeError;
}

// Окончательный ли это ответ бота по платежу. Всё остальное (above_tip, not_in_block, no_block_time,
// незнакомый ответ, ответа нет) — временный отказ: платёж остаётся в очереди и уйдёт ещё раз.
export function isSettled(result) {
  if (!result) return false;
  if (result.result === 'recorded' || result.result === 'duplicate' || result.result === 'ignored') return true;
  return result.result === 'rejected' && result.reason === 'bad_note';
}

// Бот уже получал этот платёж, а сейчас по счёту на его адрес у него нет ничего: ни засчитанного,
// ни ожидающего подтверждений. Так бывает, когда бот отозвал запись (узел дважды ответил, что
// транзакции в блоке нет), а страница видит платёж в цепочке. st — свежий ответ /api/state.
// Сервер прежней версии полей pending_zat не присылает: тогда ничего не утверждаем.
export function lostByServer(note, st) {
  const inv = ((st && st.open_invoices) || []).find((i) => i.address === note.address);
  if (!inv || !Number.isFinite(inv.pending_zat) || !Number.isFinite(inv.paid_zat)) return false;
  return inv.pending_zat === 0 && inv.paid_zat === 0 && inv.status !== 'paid' && inv.status !== 'overpaid';
}

// С какого блока начать проверку в этом тике. st — ответ /api/state; scan_from в нём — блок перед
// самым старым открытым счётом (старый сервер поля не присылает, тогда всё как раньше).
export function scanFrom(state, st) {
  const wanted = Number.isSafeInteger(st.scan_from) && st.scan_from >= 1 ? st.scan_from : null;
  let from;
  if (state.lastScanned == null) {
    from = st.tip - FIRST_LOOKBACK;
    if (wanted != null) from = Math.min(from, wanted);
  } else {
    from = state.lastScanned - RESCAN_BLOCKS + 1;
    // Открытый счёт старше всего, что эта страница проверяла (его выставили до первого запуска
    // страницы или в обычном режиме): возвращаемся к нему. Если начало неизвестно (состояние от
    // прежней версии), считаем проверенным только последний блок.
    const known = state.scanStart ?? state.lastScanned;
    if (wanted != null && wanted < known) from = Math.min(from, wanted);
  }
  return Math.max(1, from);
}

export function createScanner({ core, fetch: fetchFn, key, network, token, state, baseUrl = '', now = Date.now, onEvent = () => {}, save = () => {} }) {
  state = state && state.v === 1 ? state : newState();
  // поля, которых не было в состоянии от прежней версии страницы
  if (!Array.isArray(state.outbox)) state.outbox = [];
  if (!state.sent || typeof state.sent !== 'object') state.sent = {};
  if (!state.tries || typeof state.tries !== 'object') state.tries = {};
  if (!state.again || typeof state.again !== 'object') state.again = {};
  if (state.scanStart === undefined) state.scanStart = null;

  const deferred = new Set(); // платежи, по которым бот в этом тике уже временно отказал: до следующего тика не шлём
  const answered = new Set(); // платежи, по которым бот в этом тике ответил окончательно: состояние st о них ещё не знает

  const scrub = (text) => String(text).split(key).join('[key]');

  // Вызов WebAssembly-модуля. Его ошибки ключ не содержат; на всякий случай вычищаем ещё раз.
  function coreCall(fn) {
    try {
      return JSON.parse(fn());
    } catch (e) {
      if (isTrap(e)) throw new ScanError('wasm_trap'); // модуль больше не годится: страница заменит воркер
      throw new ScanError(`core: ${scrub(e && e.message ? e.message : e)}`);
    }
  }

  async function request(path, { method = 'GET', body, auth = true } = {}) {
    const headers = {};
    if (auth) headers.Authorization = `Bearer ${token}`;
    let text;
    if (body !== undefined) {
      text = JSON.stringify(body);
      headers['Content-Type'] = 'application/json';
    }
    // последний рубеж: запрос, в котором оказался ключ, не уходит
    if (path.includes(key) || (text && text.includes(key))) throw new ScanError('key_in_request');
    let resp;
    try {
      resp = await fetchFn(baseUrl + path, { method, headers, body: text, cache: 'no-store' });
    } catch {
      throw new ScanError('network');
    }
    if (!resp.ok) {
      let code = `http_${resp.status}`;
      try {
        code = (await resp.json()).error || code;
      } catch {
        // не JSON — оставляем код статуса
      }
      throw new ScanError(resp.status === 401 ? 'unauthorized' : code, resp.status);
    }
    return resp;
  }

  const getState = async () => (await request('/api/state')).json();

  function addRange(start, end) {
    const last = state.ranges[state.ranges.length - 1];
    if (last && last[1] === start) last[1] = end;
    else state.ranges.push([start, end]);
  }

  function inRanges(index) {
    if (index == null) return false;
    const j = BigInt(index);
    return state.ranges.some(([from, to]) => j >= BigInt(from) && j < BigInt(to));
  }

  // (а) пополнить запас адресов у бота
  async function topUp(st) {
    if (st.free_addresses >= POOL_LOW) return;
    const count = POOL_TARGET - st.free_addresses;
    const start = state.nextIndex ?? (BigInt(Math.floor(now() / 1000)) + DIVERSIFIER_OFFSET).toString();
    const addresses = coreCall(() => core.derive_addresses(key, network, start, count));
    const res = await (await request('/api/pool', { method: 'POST', body: { addresses } })).json();
    const end = (BigInt(start) + BigInt(count)).toString();
    addRange(start, end);
    state.nextIndex = end;
    save(state);
    st.free_addresses = res.free_addresses;
    onEvent({ type: 'pool', added: res.added, free: res.free_addresses });
  }

  // Отдать боту найденные платежи. Платёж уходит из очереди, только когда бот ответил окончательно.
  // При сбое сети и при временном отказе он остаётся до следующего тика. Каждый платёж шлём не больше
  // одного раза за тик, поэтому цикл конечен. Возвращает, по скольким платежам получен окончательный ответ.
  async function flush(tip) {
    let settled = 0;
    const queue = state.outbox.filter((n) => !deferred.has(noteKey(n)));
    for (let i = 0; i < queue.length; i += NOTES_PER_POST) {
      const batch = queue.slice(i, i + NOTES_PER_POST);
      let results;
      let refused = false;
      try {
        results = (await (await request('/api/notes', { method: 'POST', body: { notes: batch } })).json()).results;
      } catch (e) {
        if (e.status !== 400) throw e;
        refused = true; // сервер не принял сам запрос — повтор не поможет
        results = batch.map(() => ({ result: 'rejected', reason: e.code }));
      }
      if (!Array.isArray(results)) results = [];
      const done = new Set();
      batch.forEach((note, j) => {
        const k = noteKey(note);
        let result = results[j] || { result: 'rejected', reason: 'no_result' };
        if (!refused && !isSettled(result)) {
          const tries = state.tries[k] || { n: 0, tip: tip ?? null };
          tries.n += 1;
          // предел: 20 отказов подряд или сеть ушла вперёд на 200 блоков с первого отказа
          const stale = tip != null && tries.tip != null && tip - tries.tip > SENT_KEEP_BLOCKS;
          if (tries.n < MAX_NOTE_ATTEMPTS && !stale) {
            state.tries[k] = tries;
            deferred.add(k);
            onEvent({ type: 'note', note: publicNote(note), result: { ...result, retry: true } });
            return;
          }
          result = { ...result, gave_up: true };
        }
        done.add(k);
        answered.add(k);
        delete state.tries[k];
        state.sent[k] = note.height;
        settled += 1;
        onEvent({ type: 'note', note: publicNote(note), result });
      });
      state.outbox = state.outbox.filter((n) => !done.has(noteKey(n)));
      save(state);
    }
    return settled;
  }

  // для интерфейса: без индекса диверсификатора и прочего лишнего
  const publicNote = (n) => ({ txid: n.txid, height: n.height, value: n.value, pool: n.pool, output_index: n.output_index, address: n.address });

  // (б), (в) проверить блоки
  async function scan(st) {
    const tip = st.tip;
    if (state.lastScanned != null && state.lastScanned > tip) state.lastScanned = tip;
    const from = scanFrom(state, st);
    // возврат к старому счёту: дальше идём как при обычном навёрстывании, сохраняясь после каждой пачки
    if (state.lastScanned != null && from < state.lastScanned - RESCAN_BLOCKS + 1) state.lastScanned = from - 1;
    state.scanStart = state.scanStart == null ? from : Math.min(state.scanStart, from);
    const invoiceAddresses = new Set([...(st.open_invoices || []), ...(st.closed_invoices || [])].map((i) => i.address));
    let posted = 0;
    let size = BATCH_BLOCKS;
    let start = from;
    while (start <= tip) {
      const end = Math.min(start + size - 1, tip);
      const resp = await request(`/api/blocks?start=${start}&end=${end}`, { auth: false });
      // страница ошибки от прокси с кодом 200 не должна попасть в разбор блоков
      const type = String((resp.headers && resp.headers.get('Content-Type')) || '').trim().toLowerCase();
      if (!type.startsWith('application/octet-stream')) throw new ScanError('bad_blocks');
      const bytes = new Uint8Array(await resp.arrayBuffer());
      if (bytes.length > MAX_BATCH_BYTES) {
        // пачка больше, чем примет модуль: просим меньше блоков; один блок такого размера — уже не блок
        if (size === 1) throw new ScanError('bad_blocks');
        size = Math.max(1, Math.floor(size / 4));
        continue;
      }
      const res = coreCall(() => core.scan_blocks(key, network, bytes));
      if (res.blocks !== end - start + 1 || res.first_height !== start || res.last_height !== end) {
        throw new ScanError('incomplete_blocks'); // сервер отдал не весь диапазон — повторим позже
      }
      for (const note of res.notes) {
        // Боту уходят только платежи на адреса счетов. Остальные поступления кошелька остаются на устройстве.
        if (note.scope !== 'external') continue;
        if (!invoiceAddresses.has(note.address) && !inRanges(note.diversifier_index)) continue;
        const k = noteKey(note);
        if (state.outbox.some((n) => noteKey(n) === k)) continue;
        if (state.sent[k] !== undefined) {
          // Уже отправляли. Напоминаем, только если у бота запись пропала, и не больше MAX_REQUEUES раз.
          const again = state.again[k] || { n: 0, height: note.height };
          if (again.n >= MAX_REQUEUES || answered.has(k) || !lostByServer(note, st)) continue;
          again.n += 1;
          state.again[k] = again;
          delete state.sent[k];
        }
        state.outbox.push(note);
      }
      state.lastScanned = Math.max(end, state.lastScanned ?? 0);
      for (const k of Object.keys(state.sent)) {
        if (state.sent[k] < state.lastScanned - SENT_KEEP_BLOCKS) delete state.sent[k];
      }
      for (const k of Object.keys(state.again)) {
        if (state.again[k].height < state.lastScanned - SENT_KEEP_BLOCKS) delete state.again[k];
      }
      save(state);
      onEvent({ type: 'progress', scanned: state.lastScanned, tip });
      posted += await flush(tip);
      start = end + 1;
    }
    return posted;
  }

  async function tick() {
    deferred.clear();
    answered.clear();
    let st = null;
    try {
      st = await getState();
      if (st.network !== network) throw new ScanError('wrong_network');
      onEvent({ type: 'state', state: st });
      await topUp(st);
      // без узла бот не сможет сверить платёж с блоком: очередь не трогаем, чтобы не тратить попытки
      if (st.tip == null) throw new ScanError('node_unavailable');
      let posted = await flush(st.tip);
      posted += await scan(st);
      if (posted) {
        st = await getState(); // статусы счетов изменились
        onEvent({ type: 'state', state: st });
      }
    } catch (e) {
      if (!(e instanceof ScanError) || e.status !== 429) throw e;
      // Сервер просит не частить (429 rate_limited). Это не ошибка: всё найденное сохранено,
      // продолжим со следующего тика.
      onEvent({ type: 'idle', scanned: state.lastScanned, tip: (st && st.tip) ?? state.lastScanned, limited: true });
      return state;
    }
    onEvent({ type: 'idle', scanned: state.lastScanned, tip: st.tip ?? state.lastScanned });
    return state;
  }

  return { tick, state };
}

// --- проверка того, что ввёл пользователь (до любого сохранения) ----------------------

export const ufvkPrefix = (network) => (network === 'main' ? 'uview1' : 'uviewtest1');

// 'ok' — похоже на ключ просмотра этой сети; 'secret' — seed-фраза или ключ для трат (их вводить нельзя);
// 'not_ufvk' — что-то другое; 'empty' — пусто. Окончательно ключ проверяет WebAssembly-модуль.
export function classifyKey(raw, network) {
  const text = String(raw || '').trim();
  if (!text) return 'empty';
  const lower = text.toLowerCase();
  const words = lower.split(/\s+/);
  if (words.length >= 6 && words.every((w) => /^[a-z]+$/.test(w))) return 'secret'; // seed-фраза (12–24 слова) или её часть
  if (/^(secret-extended-key-|secret-spending-key-|usk|zxprv|xprv|tprv|age-secret-key-)/.test(lower)) return 'secret';
  if (/^(0x)?[0-9a-f]{64,128}$/.test(lower)) return 'secret'; // сырой seed или закрытый ключ в hex
  if (/^[5KLc9][1-9A-HJ-NP-Za-km-z]{50,51}$/.test(text)) return 'secret'; // закрытый ключ прозрачного адреса (WIF)
  if (words.length > 1 || !lower.startsWith(ufvkPrefix(network)) || !/^[a-z0-9]+$/.test(lower) || lower.length < 100) return 'not_ufvk';
  return 'ok';
}

// --- ссылка бота -----------------------------------------------------------------------

// Что делать с токеном из ссылки (#t=…). Пока ссылка не проверена, сохранённый сеанс не трогаем:
// иначе любая подделанная ссылка обрывала бы его, а ссылка чужого аккаунта молча стирала бы ключ.
//
//   storedToken, storedUser, hasKey — что уже лежит в этом браузере;
//   linkToken — токен из ссылки (или null);
//   check — ответ GET /api/state с токеном ссылки: { ok: true, user } или { ok: false, status };
//           пока запроса не было — не передаётся.
//
// Ответ:
//   'stored'  — новой ссылки нет: работаем с сохранённым токеном;
//   'check'   — сначала проверить токен ссылки запросом;
//   'accept'  — ссылка годна и аккаунт тот же (или в браузере ничего нет): берём её токен, ключ остаётся;
//   'confirm' — ссылка годна, но от другого аккаунта Telegram: спросить пользователя;
//   'stale'   — ссылка не принята сервером, сохранённый сеанс остаётся;
//   'expired' — ссылка не принята, и сохранённого сеанса нет;
//   'offline' — проверить не удалось (нет связи, сбой сервера): ничего не меняем.
export function linkDecision({ storedToken = null, storedUser = null, hasKey = false, linkToken = null, check } = {}) {
  if (!linkToken || linkToken === storedToken) return 'stored';
  if (!check) return 'check';
  if (check.ok) {
    if (storedUser == null && !hasKey) return 'accept';
    return storedUser != null && String(check.user) === String(storedUser) ? 'accept' : 'confirm';
  }
  if (check.status === 401) return storedToken ? 'stale' : 'expired';
  return 'offline';
}

// --- подтверждения ----------------------------------------------------------------------

// Что показать по счёту, пока оплата набирает подтверждения. inv — счёт из /api/state,
// minConfirmations — min_confirmations оттуда же. null — подтверждений никто не ждёт
// (или сервер прежней версии и полей нет).
export function pendingInfo(inv, minConfirmations) {
  const zat = inv && Number.isFinite(inv.pending_zat) ? inv.pending_zat : 0;
  if (zat <= 0) return null;
  const need = Number.isInteger(minConfirmations) && minConfirmations > 0 ? minConfirmations : null;
  let have = Number.isInteger(inv.pending_confirmations) && inv.pending_confirmations >= 0 ? inv.pending_confirmations : null;
  if (have != null && need != null) have = Math.min(have, need);
  return { zat, have, need };
}

// То же по платежу из списка «за этот сеанс»: бот записал его, но счёт ещё не окончательный.
// state — последний ответ /api/state: по нему видно, ждёт ли счёт подтверждений до сих пор.
export function paymentPending(result, state) {
  if (!result || (result.result !== 'recorded' && result.result !== 'duplicate')) return null;
  if (!Number.isInteger(result.confirmations) || !Number.isInteger(result.needed)) return null;
  if (result.final || result.confirmations >= result.needed) return null;
  let have = result.confirmations;
  if (state && result.invoice) {
    const invoices = [...(state.open_invoices || []), ...(state.closed_invoices || [])];
    const inv = invoices.find((i) => i.number === result.invoice);
    const live = inv ? pendingInfo(inv, result.needed) : null;
    if (inv && !live) return null; // счёт уже не ждёт подтверждений
    if (live && live.have != null) have = Math.max(have, live.have);
  }
  return { have: Math.min(have, result.needed), need: result.needed };
}

// Бот записал платёж, а потом отозвал запись: блок с ним выпал из цепочки. По счёту у бота снова
// ничего нет, поэтому «засчитана» показывать нельзя. Если платёж окажется в другом блоке, страница
// найдёт его там и строка обновится.
export function paymentDropped(result, state) {
  if (!result || result.retry || result.final || !result.invoice) return false;
  if (result.result !== 'recorded' && result.result !== 'duplicate') return false;
  const inv = ((state && state.open_invoices) || []).find((i) => i.number === result.invoice);
  if (!inv || !Number.isFinite(inv.pending_zat) || !Number.isFinite(inv.paid_zat)) return false;
  return inv.pending_zat === 0 && inv.paid_zat === 0;
}

// --- сбой модуля --------------------------------------------------------------------------

// restarts — сколько раз подряд воркер уже перезапускали (счётчик обнуляет удачная проверка).
export const trapAction = (restarts) => (restarts < MAX_WORKER_RESTARTS ? 'restart' : 'give_up');
