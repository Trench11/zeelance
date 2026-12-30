"""Команды Telegram и фоновый цикл наблюдателя."""

from __future__ import annotations

import asyncio
import hashlib
import html
import io
import logging
import re
import secrets
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import qrcode
from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import BufferedInputFile, LinkPreviewOptions, Message

from .config import Config
from .db import DB, iso, now_utc
from .ledger import (TAX_RATE, fmt_zec, income_by_month, kzt_from_zat, rate_basis, report_csv, report_totals,
                     tax_csv, zat_from_kzt)
from .rates import RateError, RateSource
from .texts import LANGS, STATUS_ICON, t
from .watcher import Event, drop_events, follow_wallet, process, quotes_for, recheck_blocks
from .zcash.devtool import Devtool, DevtoolError
from .zcash.lwd import LwdError
from .zcash.zip321 import payment_uri

log = logging.getLogger("zbot")

INVOICE_TTL = timedelta(hours=24)
TIP_WAIT = 5.0  # секунд ждём высоту сети при выставлении счёта: дольше пользователя не держим
UFVK_RE = re.compile(r"^uviewtest1[0-9a-z]{50,}$")

# То, чему не место в истории чата. Ключи ищем в любом месте текста: их присылают и с пояснением.
_VIEW_KEY = re.compile(r"\b(?:uview|uivk)(?:test)?1[0-9a-z]{50,}|\bzxview[a-z]*1[0-9a-z]{50,}", re.IGNORECASE)
_SPEND_KEY = re.compile(r"\bsecret-extended-key-[a-z]+1[0-9a-z]{20,}", re.IGNORECASE)
# seed-фраза: всё сообщение — 12 или 24 строчных латинских слова, можно с номерами («1. abandon 2. ability …»)
_SEED_WORD = r"(?:\d{1,2}[.)]?\s*)?[a-z]{3,8}"
_SEED = re.compile(rf"{_SEED_WORD}(?:[\s,]+{_SEED_WORD})*")
SEED_LENGTHS = (12, 24)
DELETE_RETRY_MAX_WAIT = 5.0  # секунд: дольше Telegram ждать не будем, честнее сразу сказать «не удалил»


def secret_kind(text: str | None) -> str | None:
    """Что секретного видно в тексте: 'spend' — ключ для траты или seed-фраза, 'view' — ключ просмотра."""
    if not text:
        return None
    if _SPEND_KEY.search(text):
        return "spend"
    body = text.strip()
    if body.startswith("/"):  # «/connect слово слово …»: саму команду не считаем
        body = (body.split(None, 1) + [""])[1].strip()
    if _SEED.fullmatch(body) and len(re.findall(r"[a-z]+", body)) in SEED_LENGTHS:
        return "spend"
    if _VIEW_KEY.search(text):
        return "view"
    return None


async def try_delete(m: Message) -> bool:
    """Удалить сообщение пользователя. True — только если Telegram подтвердил удаление.

    Одна повторная попытка при временных сбоях (лимит запросов, сеть). Остальные отказы окончательные:
    бот не админ в группе, сообщение старше 48 часов или уже удалено.
    """
    for attempt in (1, 2):
        try:
            await m.delete()
            return True
        except TelegramRetryAfter as e:
            if attempt == 2 or e.retry_after > DELETE_RETRY_MAX_WAIT:
                break
            await asyncio.sleep(e.retry_after)
        except TelegramNetworkError:
            if attempt == 2:
                break
            await asyncio.sleep(min(1.0, DELETE_RETRY_MAX_WAIT))
        except TelegramAPIError:
            break
    log.warning("could not delete a message with a key in chat %s", m.chat.id)
    return False


def money(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ") if x >= 100 else f"{x:,.2f}".replace(",", " ")


def parse_amount(text: str) -> int | None:
    cleaned = re.sub(r"[\s₸]|тг|kzt", "", text.lower())
    return int(cleaned) if cleaned.isdigit() and 0 < int(cleaned) <= 100_000_000 else None


_INVOICE_ARGS = re.compile(r"^\s*(\d[\d ]*\d|\d)\s*(?:₸|тг|kzt)?(?:\s+(.*))?$", re.IGNORECASE | re.DOTALL)


def parse_invoice_args(args: str) -> tuple[int, str] | None:
    """'15 000 Логотип' -> (15000, 'Логотип')"""
    m = _INVOICE_ARGS.match(args or "")
    if not m:
        return None
    amount = parse_amount(m.group(1))
    if amount is None:
        return None
    return amount, ((m.group(2) or "").strip() or "—")[:200]


def token_hash(token: str) -> str:
    """В базе лежит только SHA-256 токена страницы."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class InvoiceError(Exception):
    """Счёт не создан; key — ключ текста для ответа пользователю."""

    def __init__(self, key: str, **kw: str):
        super().__init__(key)
        self.key, self.kw = key, kw


def qr_png(data: str) -> bytes:
    buf = io.BytesIO()
    qrcode.make(data, box_size=8, border=2).save(buf, format="PNG")
    return buf.getvalue()


class App:
    def __init__(self, cfg: Config, db: DB, devtool: Devtool, rates: RateSource, lwd=None):
        self.cfg, self.db, self.devtool, self.rates = cfg, db, devtool, rates
        # общий клиент lightwalletd (тот же, что у веб-сервера): высота сети и сверка платежей с блоками
        self.lwd = lwd
        self._last_tip: int | None = None
        self.dp = Dispatcher()
        self._net_down: set[int] = set()
        self._fail_count: dict[int, int] = {}
        # /connect и /disconnect одного пользователя идут строго по очереди
        self._user_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._connecting: set[int] = set()
        # сколько проходов подряд транзакции не оказалось в её блоке (см. watcher.recheck_blocks)
        self._misses: dict[tuple, int] = {}
        self._register()

    def lang(self, message: Message) -> str:
        return self.db.user(message.from_user.id)["lang"]

    # --- команды ----------------------------------------------------------
    def _register(self) -> None:
        dp = self.dp

        @dp.message(CommandStart())
        async def start(m: Message, command: CommandObject) -> None:
            # Язык берём из Telegram только при первом знакомстве: позже /start не должен сбрасывать
            # выбор, сделанный через /lang (в приватном режиме у пользователя нет ни кошелька, ни даты подключения).
            if not self.db.has_user(m.from_user.id):
                code = (m.from_user.language_code or "ru")[:2]
                self.db.set_lang(m.from_user.id, code if code in LANGS else "en")
            payload = (command.args or "").strip()
            if payload.startswith("pay_"):
                await self.client_open(m, payload[4:])
                return
            await m.answer(t("start", self.lang(m)))

        @dp.message(Command("help"))
        async def help_(m: Message) -> None:
            await m.answer(t("help", self.lang(m)))

        @dp.message(Command("lang"))
        async def lang(m: Message) -> None:
            cur = self.lang(m)
            new = LANGS[(LANGS.index(cur) + 1) % len(LANGS)] if cur in LANGS else "ru"
            self.db.set_lang(m.from_user.id, new)
            await m.answer(t("lang_set", new))

        @dp.message(Command("privacy"))
        async def privacy(m: Message) -> None:
            await m.answer(t("privacy", self.lang(m)))

        @dp.message(Command("accountant"))
        async def accountant(m: Message) -> None:
            await m.answer(t("accountant", self.lang(m)))

        @dp.message(Command("connect"), F.chat.type != "private")
        async def connect_elsewhere(m: Message, command: CommandObject) -> None:
            await self.refuse_connect(m, command.args or "")

        @dp.message(Command("connect"))
        async def connect(m: Message, command: CommandObject) -> None:
            await self.connect(m, command.args or "")

        # Ссылка на страницу даёт доступ к счетам, а ответ /disconnect показывает их число:
        # в группе это увидели бы все участники.
        @dp.message(Command("private", "disconnect"), F.chat.type != "private")
        async def personal_only(m: Message) -> None:
            await m.answer(t("private_chat_only", self.lang(m)))

        @dp.message(Command("disconnect"))
        async def disconnect(m: Message, command: CommandObject) -> None:
            await self.disconnect(m, command.args or "")

        @dp.message(Command("private"))
        async def private(m: Message) -> None:
            await self.private(m)

        @dp.message(Command("invoice"))
        async def invoice(m: Message, command: CommandObject) -> None:
            await self.new_invoice(m, command.args or "")

        @dp.message(Command("invoices"))
        async def invoices(m: Message) -> None:
            await self.list_invoices(m)

        @dp.message(Command("tax"))
        async def tax(m: Message, command: CommandObject) -> None:
            await self.tax(m, (command.args or "").strip())

        @dp.message(Command("report"))
        async def report(m: Message, command: CommandObject) -> None:
            await self.report(m, (command.args or "").strip())

        # Ключ или seed-фраза обычным сообщением (в том числе после правки сообщения). Фильтр
        # срабатывает только на такой текст, поэтому остальные сообщения и команды он не перехватывает.
        def has_secret(m: Message) -> bool:
            return secret_kind(m.text or m.caption) is not None

        @dp.message(F.chat.type == "private", has_secret)
        @dp.edited_message(F.chat.type == "private", has_secret)
        async def secret(m: Message) -> None:
            await self.secret_in_chat(m)

    # --- обычный режим: ключ просмотра хранится на сервере, в кошельке devtool -------------
    async def key_note(self, m: Message, lang: str) -> str:
        """Убрать из чата сообщение с ключом и честно сказать, получилось ли."""
        return t("key_deleted" if await try_delete(m) else "key_not_deleted", lang) + "\n\n"

    async def refuse_connect(self, m: Message, args: str) -> None:
        """/connect вне личного чата: ключ не принимаем, сообщение с ним пробуем удалить."""
        lg = self.lang(m)
        note = await self.key_note(m, lg) if args.strip() else ""
        await m.answer(note + t("connect_private_only", lg))

    async def secret_in_chat(self, m: Message) -> None:
        """Ключ или seed-фраза обычным сообщением: убрать из чата и объяснить, что делать."""
        lg = self.lang(m)
        kind = secret_kind(m.text or m.caption)
        note = await self.key_note(m, lg)
        await m.answer(note + t("secret_spend" if kind == "spend" else "secret_view", lg))

    async def connect(self, m: Message, args: str) -> None:
        lg, uid = self.lang(m), m.from_user.id
        parts = args.split()
        # Ключ не должен оставаться в истории чата: сообщение с аргументами удаляем до любых проверок
        note = await self.key_note(m, lg) if parts else ""
        if uid in self._connecting:  # второй /connect, пока идёт первый: не ждём и кошелёк первого не трогаем
            await m.answer(note + t("connect_busy", lg))
            return
        self._connecting.add(uid)
        try:
            async with self._user_locks[uid]:
                await self._connect_locked(m, lg, uid, args, note)
        finally:
            self._connecting.discard(uid)

    async def _connect_locked(self, m: Message, lg: str, uid: int, args: str, note: str) -> None:
        parts = args.split()
        user = self.db.user(uid)  # читаем под замком: пока ждали, мог закончиться /disconnect
        if user["wallet"]:
            if user["mode"] == "private":  # вернуться к обычному режиму: ключ на сервере уже есть
                self.use_hosted(uid)
                await m.answer(note + t("hosted_on", lg))
                return
            await m.answer(note + t("connect_already", lg))
            return
        if not parts:
            await m.answer(t("connect_usage", lg))
            return
        ufvk = parts[0]
        birthday = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
        if not UFVK_RE.match(ufvk):
            await m.answer(note + t("secret_spend" if secret_kind(args) == "spend" else "connect_bad_key", lg))
            return
        await m.answer(note + t("connect_wait", lg))
        wallet = f"u{uid}"
        try:
            # Каталог есть, а в базе кошелька нет — это след оборванной попытки. Под замком пользователя
            # его можно убрать: живого подключения сейчас быть не может, а init-fvk с ним не сработает.
            await self.devtool.delete_wallet(wallet)
            await self.devtool.init_view_only(wallet, ufvk, name=f"tg{uid}", birthday=birthday)
            await self.devtool.sync(wallet)
        except (DevtoolError, OSError) as e:
            text = t("connect_fail", lg, err=html.escape(str(e)[:300]))
            try:  # на сервере не должно остаться кошелька с ключом, о котором база не знает
                await self.devtool.delete_wallet(wallet)
            except DevtoolError as cleanup:
                log.error("could not remove the wallet of %s after a failed connect: %s", uid, cleanup)
                text += t("connect_leftover", lg)
            await m.answer(text)
            return
        self.db.set_wallet(uid, wallet)
        self.use_hosted(uid)
        await m.answer(t("connect_ok", lg))

    async def disconnect(self, m: Message, args: str) -> None:
        """Убрать ключ просмотра с сервера; «/disconnect all» — ещё и все записи о пользователе.

        Ключ лежит открытым текстом в каталоге кошелька devtool, поэтому сначала удаляем каталог
        и только потом правим базу. Токен страницы и пул адресов простой /disconnect не трогает:
        он нужен и тому, кто уже перешёл в приватный режим, а старый ключ остался на сервере.
        """
        lg, uid = self.lang(m), m.from_user.id
        arg = args.strip().lower()
        if arg not in ("", "all"):
            await m.answer(t("disconnect_usage", lg))
            return
        if uid in self._connecting:
            await m.answer(t("disconnect_queued", lg))
        async with self._user_locks[uid]:
            user = self.db.user(uid)  # читаем под замком: /connect мог только что закончиться
            names = {f"u{uid}"} | ({user["wallet"]} if user["wallet"] else set())
            try:
                had_wallet = bool(user["wallet"]) or any(self.devtool.wallet_exists(n) for n in names)
                for name in sorted(names):
                    await self.devtool.delete_wallet(name)
            except (DevtoolError, OSError, ValueError) as e:
                log.error("could not delete the wallet of %s: %s", uid, e)
                await m.answer(t("disconnect_fail", lg))
                return  # базу не трогаем: по ней по-прежнему видно, что ключ на сервере
            if arg == "all":
                counts = self.db.forget_user(uid)
                self._net_down.discard(uid)
                self._fail_count.pop(uid, None)
                wallet_line = t("disconnect_all_wallet" if had_wallet else "disconnect_all_no_wallet", lg)
                await m.answer(t("disconnect_all_ok", lg, wallet=wallet_line, **counts))
                return
            if not had_wallet:
                await m.answer(t("disconnect_nothing", lg))
                return
            text = t("disconnect_ok", lg)
            if user["mode"] == "private":  # за счетами следит страница, ей ничего не мешает
                self.db.clear_wallet(uid)
                text += t("disconnect_private_note", lg)
            else:  # за этими счетами следил только удалённый кошелёк: закрываем их, как закрывает срок
                closed = self.db.expire_open_invoices(uid, now_utc())
                self.db.clear_wallet(uid)
                if closed:
                    text += t("disconnect_closed", lg, count=closed)
                text += t("disconnect_next", lg)
            await m.answer(text + t("disconnect_left", lg))

    # --- приватный режим: ключ просмотра остаётся в браузере пользователя --------
    def issue_page_token(self, uid: int) -> str:
        """Новый токен страницы (старый перестаёт работать). В базу попадает только его хеш."""
        token = secrets.token_urlsafe(32)
        self.db.set_page_token(uid, token_hash(token))
        return token

    def page_link(self, token: str, lang: str) -> str:
        # токен во фрагменте (#...): браузер не отправляет фрагмент на сервер, в логи запросов он не попадёт
        return f"{self.cfg.web_base_url}/#t={token}&lang={lang}"

    def use_hosted(self, uid: int) -> None:
        """Обычный режим: за платежами следит сервер. Ссылка на страницу перестаёт работать."""
        self.db.set_mode(uid, "hosted")
        self.db.set_page_token(uid, None)

    async def private(self, m: Message) -> None:
        lg, uid = self.lang(m), m.from_user.id
        link = self.page_link(self.issue_page_token(uid), lg)
        text = t("private_link", lg, link=html.escape(link))
        if self.db.user(uid)["wallet"]:
            text += t("private_hosted_note", lg)
        await m.answer(text, link_preview_options=LinkPreviewOptions(is_disabled=True))

    async def create_invoice(self, uid: int, amount: int, description: str):
        """Счёт в ₸ -> запись в базе. Адрес: в обычном режиме от devtool, в приватном — из пула страницы."""
        user = self.db.user(uid)
        private = user["mode"] == "private"
        if not private and not user["wallet"]:
            raise InvoiceError("need_connect")
        try:
            rate = await self.rates.kzt_per_zec()
        except RateError as e:
            raise InvoiceError("rate_fail") from e
        # Высота сети до выставления счёта: с неё страница начнёт поиск платежа. Устаревшая высота
        # годится (она только ниже), поэтому при сбое берём последнюю известную. Спрашиваем до выбора
        # адреса: между pool_next и pool_assign не должно быть ожиданий, иначе два счёта подряд
        # получили бы один и тот же адрес.
        height = await self.chain_tip(TIP_WAIT) or self._last_tip
        if private:
            address = self.db.pool_next(uid)
            if address is None:
                raise InvoiceError("private_pool_empty")
        else:
            try:
                address = await self.devtool.new_address(user["wallet"])
            except DevtoolError as e:
                raise InvoiceError("node_fail", err=html.escape(str(e))[:200]) from e
        zat = zat_from_kzt(amount, rate)
        number = self.db.next_number(uid)
        created = now_utc()
        invoice_id = self.db.add_invoice(uid, number, description, amount, rate, zat, address, created,
                                         created + INVOICE_TTL, created_height=height)
        if private:
            self.db.pool_assign(address, invoice_id)
        self.db.set_client_token(invoice_id, secrets.token_urlsafe(12))
        return self.db.invoice(invoice_id)

    async def new_invoice(self, m: Message, args: str) -> None:
        lg, uid = self.lang(m), m.from_user.id
        user = self.db.user(uid)
        if user["mode"] != "private" and not user["wallet"]:
            await m.answer(t("need_connect", lg))
            return
        parsed = parse_invoice_args(args)
        if parsed is None:
            await m.answer(t("invoice_usage", lg))
            return
        try:
            inv = await self.create_invoice(uid, *parsed)
        except InvoiceError as e:
            await m.answer(t(e.key, lg, **e.kw))
            return
        png, caption, uri = self.invoice_view(inv, lg)
        await m.answer_photo(BufferedInputFile(png, f"{inv['number']}.png"), caption=caption)
        await m.answer(t("invoice_link", lg, uri=html.escape(uri)))
        me = await m.bot.me()
        await m.answer(t("client_link", lg, link=f"https://t.me/{me.username}?start=pay_{inv['client_token']}"))

    def invoice_view(self, inv, lang: str) -> tuple[bytes, str, str]:
        uri = payment_uri(inv["address"], inv["amount_zat"], memo=inv["number"],
                          message=f"{inv['number']} {inv['description']}"[:120])
        caption = t("invoice_card", lang, number=inv["number"], description=html.escape(inv["description"]),
                    kzt=money(inv["amount_kzt"]), zec=fmt_zec(inv["amount_zat"]), rate=money(inv["rate_kzt"]),
                    expires=inv["expires_at"][:16])
        return qr_png(uri), caption, uri

    async def client_open(self, m: Message, token: str) -> None:
        """Заказчик открыл ссылку из счёта: показываем ему счёт и обещаем чек."""
        lg = self.lang(m)
        inv = self.db.invoice_by_token(token) if re.fullmatch(r"[A-Za-z0-9_-]{8,40}", token) else None
        if inv is None or inv["status"] in ("paid", "overpaid"):
            await m.answer(t("client_bad", lg))
            return
        if inv["client_chat"] is None and m.from_user.id != inv["tg_id"]:
            self.db.set_client_chat(inv["id"], m.chat.id)
        png, caption, uri = self.invoice_view(inv, lg)
        await m.answer(t("client_intro", lg))
        await m.answer_photo(BufferedInputFile(png, f"{inv['number']}.png"), caption=caption)
        await m.answer(t("invoice_link", lg, uri=html.escape(uri)))

    async def list_invoices(self, m: Message) -> None:
        lg, uid = self.lang(m), m.from_user.id
        rows = self.db.invoices(uid, 15)
        if not rows:
            await m.answer(t("no_invoices", lg))
            return
        now = iso(now_utc())
        lines = [t("invoices_title", lg)]
        for r in rows:
            status = "expired" if r["status"] == "open" and r["expires_at"] < now else r["status"]
            paid = f" · {fmt_zec(r['paid_zat'])}/{fmt_zec(r['amount_zat'])} ZEC" if r["paid_zat"] else f" · {fmt_zec(r['amount_zat'])} ZEC"
            lines.append(f"{STATUS_ICON.get(status, '•')} <b>{r['number']}</b> {money(r['amount_kzt'])} ₸{paid} — {html.escape(r['description'][:40])}")
        await m.answer("\n".join(lines))

    async def report(self, m: Message, arg: str) -> None:
        lg, uid = self.lang(m), m.from_user.id
        today = now_utc()
        if arg:
            mm = re.fullmatch(r"(\d{4})-(\d{2})", arg)
            if not mm or not 1 <= int(mm.group(2)) <= 12:
                await m.answer(t("report_usage", lg))
                return
            year, month = int(mm.group(1)), int(mm.group(2))
        else:
            year, month = today.year, today.month
        start = datetime(year, month, 1, tzinfo=timezone.utc)
        end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=timezone.utc)
        period = f"{year}-{month:02d}"
        rows = self.db.income(uid, iso(start), iso(end))
        if not rows:
            await m.answer(t("report_empty", lg, period=period))
            return
        zat, kzt = report_totals(rows)
        caption = t("report_summary", lg, period=period, count=len(rows), zec=fmt_zec(zat), kzt=money(kzt), tax=money(round(kzt * 0.04, 2)))
        at_detection = sum(rate_basis(r) == "detection" for r in rows)
        if at_detection:  # исторический курс не нашёлся: такие строки помечены и в файле
            caption += t("report_detection_note", lg, count=at_detection)
        await m.answer_document(BufferedInputFile(report_csv(rows).encode("utf-8-sig"), f"income-{period}.csv"), caption=caption)

    async def tax(self, m: Message, arg: str) -> None:
        """Черновик для декларации: доход по месяцам за полугодие или год и оценка налога."""
        lg, uid = self.lang(m), m.from_user.id
        today = now_utc()
        if not arg:
            arg = f"{today.year}-H{1 if today.month <= 6 else 2}"
        mm = re.fullmatch(r"(\d{4})(?:-H([12]))?", arg.upper())
        if not mm:
            await m.answer(t("tax_usage", lg))
            return
        year, half = int(mm.group(1)), mm.group(2)
        first, last = (1, 12) if half is None else ((1, 6) if half == "1" else (7, 12))
        start = datetime(year, first, 1, tzinfo=timezone.utc)
        end = datetime(year + (last == 12), last % 12 + 1, 1, tzinfo=timezone.utc)
        period = arg.upper()
        rows = self.db.income(uid, iso(start), iso(end))
        if not rows:
            await m.answer(t("tax_empty", lg, period=period))
            return
        months = income_by_month(rows)
        total = round(sum(k for _, k in months.values()), 2)
        lines = "\n".join(f"• {mo}: {money(k)} ₸ ({n})" for mo, (n, k) in sorted(months.items()))
        await m.answer_document(
            BufferedInputFile(tax_csv(period, months).encode("utf-8-sig"), f"tax-{period}.csv"),
            caption=t("tax_summary", lg, period=period, months=lines, kzt=money(total), count=len(rows),
                      rate=f"{TAX_RATE * 100:g}", tax=money(round(total * TAX_RATE, 2))),
        )

    async def notify_client(self, bot: Bot, ev: Event) -> None:
        inv = self.db.invoice(ev.invoice["id"]) if ev.invoice is not None else None
        if inv is None or not inv["client_chat"] or ev.kind not in ("paid", "overpaid", "partial"):
            return
        lang = self.db.user(inv["client_chat"])["lang"]
        if ev.kind == "partial":
            text = t("client_partial", lang, number=inv["number"], zec=fmt_zec(ev.zat),
                     total=fmt_zec(inv["amount_zat"]), missing=fmt_zec(inv["amount_zat"] - ev.zat))
        else:
            text = t("client_paid", lang, number=inv["number"], zec=fmt_zec(ev.zat), txid=ev.txid)
        try:
            await bot.send_message(inv["client_chat"], text)
        except Exception:  # noqa: BLE001 — заказчик мог заблокировать бота
            log.warning("could not notify client of %s", inv["number"])

    # --- наблюдатель ----------------------------------------------------------
    def render(self, ev: Event, lang: str) -> str:
        zec = fmt_zec(ev.zat)
        if ev.kind == "orphan":
            return t("ev_orphan", lang, zec=zec, memo=html.escape(ev.memo or "—"), txid=ev.txid)
        inv = ev.invoice
        if ev.kind == "pending":
            return t("ev_pending", lang, number=inv["number"], zec=zec)
        if ev.kind == "seen":
            return t("ev_seen", lang, number=inv["number"], zec=zec, height=ev.height, have=ev.confirmations, need=ev.needed)
        if ev.kind == "dropped":
            if ev.height is None:  # так и не попал в блок
                return t("ev_dropped_unmined", lang, number=inv["number"], zec=zec, txid=ev.txid)
            return t("ev_dropped", lang, number=inv["number"], zec=zec, height=ev.height, txid=ev.txid)
        if ev.kind == "partial":
            return t("ev_partial", lang, number=inv["number"], zec=zec, total=fmt_zec(inv["amount_zat"]),
                     missing=fmt_zec(inv["amount_zat"] - ev.zat))
        kzt = ev.kzt if ev.kzt is not None else kzt_from_zat(ev.zat, inv["rate_kzt"])
        text = t("ev_paid", lang, number=inv["number"], description=html.escape(inv["description"]), zec=zec,
                 kzt=money(kzt), height=ev.height, txid=ev.txid)
        if ev.kind == "overpaid":
            text += t("ev_overpaid", lang, extra=fmt_zec(ev.zat - inv["amount_zat"]))
        if ev.late:
            text += t("ev_late", lang)
        if ev.memo_mismatch:
            text += t("ev_memo", lang)
        return text

    async def chain_tip(self, max_wait: float | None = None) -> int | None:
        """Высота сети от общего lightwalletd; None — узел недоступен (или не настроен)."""
        if self.lwd is None:
            return None
        try:
            tip = await (asyncio.wait_for(self.lwd.tip(), max_wait) if max_wait else self.lwd.tip())
        except (LwdError, asyncio.TimeoutError):
            return None
        self._last_tip = tip
        return tip

    async def check_user(self, bot: Bot, user, tip: int | None = None) -> None:
        """Обычный режим: синхронизировать кошелёк и разобрать его платежи. tip — высота сети на начало прохода."""
        uid, wallet, lang = user["tg_id"], user["wallet"], user["lang"]
        try:
            await self.devtool.sync(wallet)
            txs = await self.devtool.transactions(wallet)
            rate = await self.rates.kzt_per_zec()
            quotes = await quotes_for(self.db, uid, txs, self.rates, now_utc())  # курс на время блока
        except (DevtoolError, RateError) as e:
            if self.db.wallet_of(uid) != wallet:  # кошелёк отключили во время проверки: это не сбой сети
                return
            self._fail_count[uid] = self._fail_count.get(uid, 0) + 1
            log.warning("check failed for %s (%s): %s", uid, self._fail_count[uid], e)
            if self._fail_count[uid] == 3 and uid not in self._net_down:
                self._net_down.add(uid)
                await bot.send_message(uid, t("net_down", lang, err=html.escape(str(e))[:150]))
            return
        if self.db.wallet_of(uid) != wallet:  # /disconnect успел сработать, пока шёл sync: ничего не записываем
            return
        self._fail_count[uid] = 0
        if uid in self._net_down:
            self._net_down.discard(uid)
            await bot.send_message(uid, t("net_up", lang))
        now, need = now_utc(), self.cfg.min_confirmations
        # незасчитанные платежи идут за кошельком: блок мог выпасть из цепочки, транзакция — истечь
        dropped, absent = follow_wallet(self.db, uid, txs)
        events = drop_events(self.db, dropped, now, tip=tip, min_confirmations=need)
        events += process(self.db, uid, txs, rate, now, quotes, tip=tip, min_confirmations=need)
        if absent and tip is not None and self.lwd is not None:
            # кошелёк транзакцию больше не показывает: что с ней, видно по самому блоку
            events += await recheck_blocks(self.db, uid, absent, self.lwd, tip, need, now, check_memo=True,
                                           misses=self._misses)
        await self.deliver(bot, uid, lang, events)

    async def recheck_user(self, bot: Bot, uid: int, tip: int) -> None:
        """Платежи, ждущие подтверждений, у тех, за кем не следит кошелёк на сервере (приватный режим,
        отключённый кошелёк): сверяем с блоками сами, открытая страница для этого не нужна."""
        user = self.db.user(uid)
        rows = [dict(p) for p in self.db.nonfinal_payments(uid, mined_only=True)]
        events = await recheck_blocks(self.db, uid, rows, self.lwd, tip, self.cfg.min_confirmations, now_utc(),
                                      check_memo=user["mode"] == "hosted", misses=self._misses)
        await self.deliver(bot, uid, user["lang"], events)

    async def deliver(self, bot: Bot, uid: int, lang: str, events: list[Event]) -> None:
        """Уведомления фрилансеру и заказчику — одинаковые в обычном и приватном режиме."""
        for ev in events:
            await bot.send_message(uid, self.render(ev, lang))
            await self.notify_client(bot, ev)

    async def watch_once(self, bot: Bot) -> None:
        """Один проход наблюдателя. Высоту сети спрашиваем один раз, до любой синхронизации:
        без неё платежи записываются, но в этом проходе ничего не засчитывается."""
        tip = await self.chain_tip()
        hosted: set[int] = set()
        for user in self.db.connected_users():
            hosted.add(user["tg_id"])
            try:
                await self.check_user(bot, user, tip)
            except Exception:  # noqa: BLE001 — наблюдатель не должен падать
                log.exception("watcher error for %s", user["tg_id"])
        if tip is None or self.lwd is None:
            return
        for uid in self.db.users_with_unconfirmed():
            if uid in hosted:  # их записи только что прошли по кошельку
                continue
            try:
                await self.recheck_user(bot, uid, tip)
            except Exception:  # noqa: BLE001
                log.exception("confirmation check error for %s", uid)

    async def watch_forever(self, bot: Bot) -> None:
        while True:
            try:
                await self.watch_once(bot)
            except Exception:  # noqa: BLE001 — наблюдатель не должен падать
                log.exception("watcher cycle failed")
            await asyncio.sleep(self.cfg.poll_seconds)
