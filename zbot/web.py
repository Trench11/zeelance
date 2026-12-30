"""Веб-сервер приватного режима (aiohttp, внутри процесса бота).

Что он делает:
  * отдаёт страницу (web/app) и WebAssembly-модуль (pkg) — ключ просмотра обрабатывается только в браузере;
  * ретранслирует компактные блоки от lightwalletd (публичные данные сети, без авторизации);
  * принимает от страницы адреса под счета и найденные платежи (по токену из /private).

Ключа просмотра сервер не получает. Странице он верит не во всём: существование транзакции и время блока
проверяет сам по блоку, а сумму и получателя проверить не может — их видит только владелец ключа.
Платёж засчитывается не сразу, а когда блок наберёт MIN_CONFIRMATIONS подтверждений; за этим следит
наблюдатель бота (bot.py, watcher.py), открытая страница для этого не нужна.
Тела запросов и токены в логи не пишутся.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import math
import re
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aiohttp import web

from .bot import App, token_hash
from .db import iso, now_utc, parse_iso
from .ledger import FINAL, confirmations
from .rates import RateError
from .texts import t
from .watcher import process, quotes_for
from .zcash import pbwire
from .zcash.listtx import TxOutput, WalletTx
from .zcash.lwd import MAX_RANGE, Lightwalletd, LwdError, endpoint

log = logging.getLogger("zbot.web")

CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; img-src 'self' data:; "
       "style-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",  # то же, что frame-ancestors, для старых браузеров
}
HSTS = "max-age=31536000"  # только когда страница отдаётся по https (WEB_BASE_URL)
# Отдаём только файлы с этими расширениями; тип задаём сами (с nosniff он обязан быть верным)
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".wasm": "application/wasm",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}
STATIC_NAME = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,80}$")

MAX_BODY = 128 * 1024  # байт на запрос
MAX_POOL_ITEMS = 100  # адресов за один запрос
MAX_POOL_FREE = 200  # свободных адресов на пользователя
MAX_NOTES = 50  # платежей за один запрос
MAX_ZAT = 21_000_000 * 100_000_000
POOLS = {"orchard", "ironwood"}  # у адресов счетов нет получателя Sapling: такой платёж — выдумка

# С какого блока странице искать платежи, если своей отметки у неё нет (scan_from в /api/state)
BLOCK_SECONDS = 75  # целевое время блока Zcash
SCAN_MAX_BLOCKS = 20_000  # глубже вершины не отправляем
SCAN_GRACE = timedelta(days=3)  # счёт, просроченный давнее, начало поиска уже не отодвигает

# Ретранслятор блоков открыт всем, кто знает адрес страницы, а сервер блоков — чужой. Общий запас на всех:
# запрос блоков стоит «число блоков + RELAY_REQUEST_COST», запрос высоты — RELAY_TIP_COST. Одна страница,
# навёрстывающая 20 000 блоков пачками по 500, тратит 20 800 и ограничения не замечает; дальше запас
# пополняется на RELAY_REFILL в секунду (один запрос на 1000 блоков раз в ~20 секунд).
RELAY_CAPACITY = 42_000
RELAY_REFILL = 50.0
RELAY_REQUEST_COST = 20
RELAY_TIP_COST = 5
# Запросы по токену: запас на пользователя. Обычная страница делает несколько запросов за 10–15 секунд.
USER_CAPACITY = 240
USER_REFILL = 4.0

_BECH32 = "[02-9ac-hj-np-z]"
ADDRESS_RE = {  # unified-адрес своей сети
    "test": re.compile(rf"^utest1{_BECH32}{{40,400}}$"),
    "main": re.compile(rf"^u1{_BECH32}{{40,400}}$"),
}
DIV_INDEX_RE = re.compile(r"^(0|[1-9]\d{0,26})$")  # индекс диверсификатора: до 88 бит
TXID_RE = re.compile(r"^[0-9a-f]{64}$")


class ApiError(Exception):
    def __init__(self, status: int, code: str, retry_after: float | None = None):
        super().__init__(code)
        self.status, self.code, self.retry_after = status, code, retry_after


class TokenBucket:
    """Запас запросов: тратится на каждый запрос и пополняется со временем."""

    def __init__(self, capacity: float, per_second: float, clock: Callable[[], float] = time.monotonic):
        self.capacity, self.per_second, self.clock = capacity, per_second, clock
        self.tokens, self.at = float(capacity), clock()

    def take(self, cost: float) -> float:
        """0 — запрос можно выполнить (запас уменьшен); иначе через сколько секунд его хватит."""
        now = self.clock()
        self.tokens = min(self.capacity, self.tokens + (now - self.at) * self.per_second)
        self.at = now
        if cost <= self.tokens:
            self.tokens -= cost
            return 0.0
        return (cost - self.tokens) / self.per_second


def user_ref(key: bytes, tg_id: int) -> str:
    """Непрозрачное постоянное имя пользователя для страницы: по нему она отличает свой аккаунт от чужого.
    Telegram id из него не восстановить, от токена страницы оно не зависит."""
    return hmac.new(key, str(tg_id).encode("ascii"), hashlib.sha256).hexdigest()[:32]


def estimate_height(created_at: str, tip: int, now: datetime) -> int:
    """Высота сети в момент создания счёта, если её тогда не записали: 75 секунд на блок, с запасом вниз."""
    age = max((now - parse_iso(created_at)).total_seconds(), 0)
    return max(tip - int(age / BLOCK_SECONDS * 1.5) - 100, 1)


def scan_from(invoices: list, tip: int | None, now: datetime) -> int | None:
    """Блок, с которого странице начинать поиск: перед самым старым из незакрытых счетов.

    У счетов без записанной высоты она оценивается по времени создания. Оценка с каждым блоком уходит
    вниз, поэтому сервер записывает её счёту при первом же запросе (см. WebApi.state): иначе страница
    принимала бы каждое новое значение за ещё более старый счёт и проверяла весь отрезок заново.
    """
    lowest: int | None = None
    for inv in invoices:
        height = inv["created_height"]
        if height is None:
            if tip is None:
                continue
            height = estimate_height(inv["created_at"], tip, now)
        lowest = height if lowest is None else min(lowest, height)
    if lowest is None:
        return None
    start = lowest - 1
    if tip is not None:
        start = max(start, tip - SCAN_MAX_BLOCKS)
    return max(start, 1)


@dataclass(frozen=True)
class Note:
    """Платёж, как его сообщила страница (то же, что возвращает scan_blocks)."""

    txid: str
    height: int
    value: int
    pool: str
    output_index: int
    address: str
    scope: str


def _is_int(x: object, low: int, high: int) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and low <= x <= high


def parse_note(raw: object) -> Note | None:
    if not isinstance(raw, dict):
        return None
    txid, address, pool, scope = raw.get("txid"), raw.get("address"), raw.get("pool"), raw.get("scope")
    if not (isinstance(txid, str) and TXID_RE.match(txid) and isinstance(address, str) and len(address) <= 500
            and pool in POOLS and scope in ("external", "internal")
            and _is_int(raw.get("height"), 1, 2**31) and _is_int(raw.get("value"), 1, MAX_ZAT)
            and _is_int(raw.get("output_index"), 0, 100_000)):
        return None
    return Note(txid, raw["height"], raw["value"], pool, raw["output_index"], address, scope)


class WebApi:
    def __init__(self, app: App, bot, lwd: Lightwalletd | None = None, clock: Callable[[], float] = time.monotonic):
        self.app, self.db, self.bot = app, app.db, bot
        self.network = app.cfg.network
        # Один клиент lightwalletd на весь бот (его создаёт __main__); свой — только если общего нет
        shared = lwd or getattr(app, "lwd", None)
        self._own_lwd = shared is None
        self.lwd = shared or Lightwalletd(endpoint(app.cfg.lightwalletd, app.cfg.network))
        self.app_dir, self.pkg_dir = Path(app.cfg.web_app_dir), Path(app.cfg.web_pkg_dir)
        self.min_confirmations = app.cfg.min_confirmations
        self.hsts = app.cfg.web_base_url.lower().startswith("https://")
        # ключ для имён пользователей выводится из токена бота; сам токен никуда не уходит
        self._ref_key = hmac.new(app.cfg.bot_token.encode("utf-8"), b"zeelance/page-user/v1", hashlib.sha256).digest()
        self._clock = clock
        self._relay = TokenBucket(RELAY_CAPACITY, RELAY_REFILL, clock)
        self._user_buckets: dict[int, TokenBucket] = {}
        # платежи одного пользователя обрабатываем по очереди
        self._locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    def build(self) -> web.Application:
        application = web.Application(middlewares=[self._guard], client_max_size=MAX_BODY)
        application.add_routes([
            web.get("/", self.index),
            web.get("/api/tip", self.tip),
            web.get("/api/blocks", self.blocks),
            web.get("/api/state", self.state),
            web.post("/api/pool", self.pool),
            web.post("/api/notes", self.notes),
            web.get("/pkg/{name}", self.pkg_file),
            web.get("/{name}", self.app_file),
        ])

        async def close(_: web.Application) -> None:
            if self._own_lwd:  # общий клиент закрывает тот, кто его создал
                await self.lwd.close()

        application.on_cleanup.append(close)
        return application

    # --- общее -----------------------------------------------------------------
    @web.middleware
    async def _guard(self, request: web.Request, handler) -> web.StreamResponse:
        """Заголовки безопасности на каждый ответ; ошибки API — в JSON, без подробностей."""
        try:
            resp = await handler(request)
        except ApiError as e:
            resp = web.json_response({"error": e.code}, status=e.status)
            if e.retry_after:
                resp.headers["Retry-After"] = str(math.ceil(e.retry_after))
        except web.HTTPException as e:
            resp = web.json_response({"error": e.reason or "error"}, status=e.status)
        except Exception:  # noqa: BLE001 — в лог только метод и путь: ни тела, ни заголовков
            log.exception("web handler failed: %s %s", request.method, request.path)
            resp = web.json_response({"error": "internal"}, status=500)
        resp.headers.update(SECURITY_HEADERS)
        if self.hsts:
            resp.headers["Strict-Transport-Security"] = HSTS
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def _user(self, request: web.Request):
        """Пользователь по токену страницы. В базе только SHA-256 токена; сравнение за постоянное время."""
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme != "Bearer" or not 20 <= len(token) <= 200:
            raise ApiError(401, "unauthorized")
        digest = token_hash(token)
        user = self.db.user_by_token_hash(digest)
        if user is None or not hmac.compare_digest(user["page_token_hash"] or "", digest):
            raise ApiError(401, "unauthorized")
        bucket = self._user_buckets.get(user["tg_id"])
        if bucket is None:  # запас заводим только для настоящих токенов: чужие запросы память не занимают
            bucket = self._user_buckets[user["tg_id"]] = TokenBucket(USER_CAPACITY, USER_REFILL, self._clock)
        self._limit(bucket, 1)
        return user

    @staticmethod
    def _limit(bucket: TokenBucket, cost: float) -> None:
        wait = bucket.take(cost)
        if wait:
            raise ApiError(429, "rate_limited", retry_after=wait)

    @staticmethod
    async def _json(request: web.Request) -> dict:
        try:
            body = json.loads(await request.read())  # размер ограничен client_max_size
        except (ValueError, UnicodeDecodeError) as e:
            raise ApiError(400, "bad_json") from e
        if not isinstance(body, dict):
            raise ApiError(400, "bad_json")
        return body

    # --- страница ----------------------------------------------------------------
    def _file(self, directory: Path, name: str) -> web.FileResponse:
        suffix = Path(name).suffix
        if not STATIC_NAME.match(name) or ".." in name or suffix not in STATIC_TYPES:
            raise web.HTTPNotFound()
        path = directory / name
        if not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Content-Type": STATIC_TYPES[suffix], "Cache-Control": "no-cache"})

    async def index(self, request: web.Request) -> web.FileResponse:
        return self._file(self.app_dir, "index.html")

    async def app_file(self, request: web.Request) -> web.FileResponse:
        return self._file(self.app_dir, request.match_info["name"])

    async def pkg_file(self, request: web.Request) -> web.FileResponse:
        return self._file(self.pkg_dir, request.match_info["name"])

    # --- ретранслятор блоков (публичные данные) -----------------------------------
    async def tip(self, request: web.Request) -> web.Response:
        self._limit(self._relay, RELAY_TIP_COST)
        try:
            return web.json_response({"height": await self.lwd.tip()})
        except LwdError as e:
            raise ApiError(502, "node_unavailable") from e

    async def blocks(self, request: web.Request) -> web.Response:
        try:
            start, end = int(request.query["start"]), int(request.query["end"])
        except (KeyError, ValueError) as e:
            raise ApiError(400, "bad_range") from e
        if not 0 < start <= end or end - start >= MAX_RANGE:
            raise ApiError(400, "bad_range")
        self._limit(self._relay, end - start + 1 + RELAY_REQUEST_COST)
        try:
            raw = await self.lwd.blocks(start, end)
        except LwdError as e:
            raise ApiError(502, "node_unavailable") from e
        return web.Response(body=pbwire.frame(raw), content_type="application/octet-stream")

    # --- API страницы (по токену) --------------------------------------------------
    async def state(self, request: web.Request) -> web.Response:
        user = self._user(request)
        uid = user["tg_id"]
        try:
            tip = await self.lwd.tip()
        except LwdError:
            tip = None  # страница покажет, что сеть недоступна, и попробует позже
        now_dt = now_utc()
        now = iso(now_dt)
        waiting = self.db.pending_by_invoice(uid)  # платежи, которые замечены, но ещё не засчитаны
        to_scan = self.db.invoices_to_scan(uid, now_dt - SCAN_GRACE)
        if tip is not None and any(inv["created_height"] is None for inv in to_scan):
            # счета, выставленные до обновления или пока узел молчал: закрепляем оценку высоты один раз
            for inv in to_scan:
                if inv["created_height"] is None:
                    self.db.set_created_height(inv["id"], estimate_height(inv["created_at"], tip, now_dt))
            to_scan = self.db.invoices_to_scan(uid, now_dt - SCAN_GRACE)

        def view(inv) -> dict:
            status = "expired" if inv["status"] == "open" and inv["expires_at"] < now else inv["status"]
            pending_zat, pending_height = waiting.get(inv["id"], (0, None))
            return {"number": inv["number"], "address": inv["address"], "amount_zat": inv["amount_zat"],
                    "status": status, "paid_zat": inv["paid_zat"], "late": bool(inv["late"]),
                    "amount_kzt": inv["amount_kzt"], "description": inv["description"],
                    "pending_zat": pending_zat,
                    "pending_confirmations": confirmations(pending_height, tip) if pending_zat else None}

        return web.json_response({
            # user — чтобы страница не применила сохранённый ключ к ссылке от другого аккаунта;
            # это не Telegram id, а его HMAC: одинаковый при любой ссылке этого пользователя
            "user": user_ref(self._ref_key, uid), "mode": user["mode"], "lang": user["lang"], "network": self.network,
            "free_addresses": self.db.pool_free(uid), "tip": tip,
            "min_confirmations": self.min_confirmations,
            "scan_from": scan_from(to_scan, tip, now_dt),
            "open_invoices": [view(i) for i in self.db.invoices_by_state(uid, final=False, limit=50)],
            "closed_invoices": [view(i) for i in self.db.invoices_by_state(uid, final=True, limit=5)],
        })

    async def pool(self, request: web.Request) -> web.Response:
        """Адреса под будущие счета. Первый же запрос переводит пользователя в приватный режим."""
        user = self._user(request)
        uid = user["tg_id"]
        items = (await self._json(request)).get("addresses")
        if not isinstance(items, list) or not 0 < len(items) <= MAX_POOL_ITEMS:
            raise ApiError(400, "bad_addresses")
        unique: dict[str, str] = {}
        for item in items:
            address, index = (item.get("address"), item.get("diversifier_index")) if isinstance(item, dict) else (None, None)
            if not (isinstance(address, str) and ADDRESS_RE[self.network].match(address)
                    and isinstance(index, str) and DIV_INDEX_RE.match(index)):
                raise ApiError(400, "bad_addresses")
            unique.setdefault(address, index)  # повторы в запросе пропускаем
        room = max(MAX_POOL_FREE - self.db.pool_free(uid), 0)
        added = self.db.pool_add(uid, list(unique.items())[:room])
        free = self.db.pool_free(uid)
        switched = user["mode"] != "private"
        if switched:
            self.db.set_mode(uid, "private")
        if switched or added:  # владелец должен знать, что его страница (или чужая) дала боту адреса
            text = (t("private_on", user["lang"], count=free) if switched
                    else t("private_pool_added", user["lang"], count=added, free=free))
            try:
                await self.bot.send_message(uid, text)
            except Exception:  # noqa: BLE001 — уведомление не критично
                log.warning("could not notify %s about the address pool", uid)
        return web.json_response({"free_addresses": free, "added": added})

    async def notes(self, request: web.Request) -> web.Response:
        """Платежи, найденные страницей. Каждый проверяется по блоку и идёт тем же путём, что и в обычном режиме."""
        user = self._user(request)
        uid = user["tg_id"]
        raw_notes = (await self._json(request)).get("notes")
        if not isinstance(raw_notes, list) or not 0 < len(raw_notes) <= MAX_NOTES:
            raise ApiError(400, "bad_notes")
        async with self._locks[uid]:
            return web.json_response({"results": await self._take_notes(uid, user["lang"], raw_notes)})

    async def _take_notes(self, uid: int, lang: str, raw_notes: list) -> list[dict]:
        results: list[dict] = [{} for _ in raw_notes]
        verified: list[tuple[int, Note, WalletTx]] = []
        tip: int | None = None
        blocks: dict[int, pbwire.BlockInfo] = {}
        try:
            for i, raw in enumerate(raw_notes):
                note = parse_note(raw)
                if note is None:
                    results[i] = {"result": "rejected", "reason": "bad_note"}
                    continue
                results[i] = {"txid": note.txid, "output_index": note.output_index, "height": note.height}
                if note.scope != "external":  # сдача самому себе — не доход
                    results[i] |= {"result": "ignored", "reason": "not_external"}
                    continue
                # Свой адрес — из пула страницы или адрес любого счёта этого пользователя: счета, выставленные
                # в обычном режиме, после перехода в приватный видит только страница.
                if not (self.db.pool_has(uid, note.address) or self.db.invoice_by_address(uid, note.address)):
                    results[i] |= {"result": "ignored", "reason": "unknown_address"}
                    continue
                if tip is None:
                    tip = await self.lwd.tip()
                if note.height > tip:
                    results[i] |= {"result": "rejected", "reason": "above_tip"}
                    continue
                if note.height not in blocks:
                    blocks[note.height] = await self.lwd.block(note.height)
                block = blocks[note.height]
                if note.txid not in block.txids:  # такой транзакции в этом блоке нет
                    results[i] |= {"result": "rejected", "reason": "not_in_block"}
                    continue
                if block.time <= 0:
                    results[i] |= {"result": "rejected", "reason": "no_block_time"}
                    continue
                # время берём из блока, а не у страницы
                tx = WalletTx(txid=note.txid, mined_height=note.height, status="mined",
                              mined_at=datetime.fromtimestamp(block.time, timezone.utc),
                              outputs=[TxOutput(index=note.output_index, pool=note.pool, zatoshi=note.value,
                                                received_by="page", to_address=note.address)])
                verified.append((i, note, tx))
        except LwdError as e:
            raise ApiError(502, "node_unavailable") from e
        if not verified:
            return results

        txs = [tx for _, _, tx in verified]
        now = now_utc()
        try:
            rate = await self.app.rates.kzt_per_zec()
            quotes = await quotes_for(self.db, uid, txs, self.app.rates, now)
        except RateError as e:
            raise ApiError(503, "rate_unavailable") from e
        # Пока ждали узел и курс, пользователь мог стереть свои данные (/disconnect all) или сменить ссылку:
        # тогда ничего не записываем. Дальше до конца записи нет ни одного await, так что окно закрыто.
        if not self.db.has_user(uid):
            raise ApiError(401, "unauthorized")
        known = [self.db.payment_exists(uid, note.txid, note.output_index) for _, note, _ in verified]
        # записка в компактных блоках недоступна, поэтому её не сверяем: счёт находится по адресу
        # tip здесь известен всегда: без него ни один платёж не прошёл бы проверку выше
        events = process(self.db, uid, txs, rate, now, quotes, check_memo=False,
                         tip=tip, min_confirmations=self.min_confirmations)
        for (i, note, _), was_known in zip(verified, known):
            results[i] |= {"result": "duplicate" if was_known else "recorded",
                           "confirmations": confirmations(note.height, tip), "needed": self.min_confirmations}
            inv = self.db.invoice_by_address(uid, note.address)
            if inv is not None:
                results[i] |= {"invoice": inv["number"], "invoice_status": inv["status"],
                               "final": inv["status"] in FINAL}
        try:
            await self.app.deliver(self.bot, uid, lang, events)
        except Exception:  # noqa: BLE001 — платёж уже записан; сбой Telegram не должен ронять запрос
            log.warning("could not deliver %s payment notifications to %s", len(events), uid)
        return results


async def start_web(app: App, bot, lwd: Lightwalletd | None = None) -> web.AppRunner:
    """Запустить сервер рядом с polling. Журнал запросов выключен: в нём нечего хранить."""
    api = WebApi(app, bot, lwd)
    for directory in (api.app_dir, api.pkg_dir):
        if not directory.is_dir():
            log.warning("web: %s is missing, the private-mode page will not load", directory)
    runner = web.AppRunner(api.build(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, app.cfg.web_host, app.cfg.web_port).start()
    log.info("web: private-mode page at %s (listening on %s:%s)", app.cfg.web_base_url, app.cfg.web_host, app.cfg.web_port)
    return runner
