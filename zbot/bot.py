"""Команды Telegram и фоновый цикл наблюдателя."""

from __future__ import annotations

import asyncio
import html
import io
import logging
import re
import shutil
from datetime import datetime, timedelta, timezone

import qrcode
from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import BufferedInputFile, Message

from .config import Config
from .db import DB, iso, now_utc
from .ledger import fmt_zec, kzt_from_zat, report_csv, report_totals, zat_from_kzt
from .rates import RateError, RateSource
from .texts import STATUS_ICON, t
from .watcher import Event, process
from .zcash.devtool import Devtool, DevtoolError
from .zcash.zip321 import payment_uri

log = logging.getLogger("zbot")

INVOICE_TTL = timedelta(hours=24)
UFVK_RE = re.compile(r"^uviewtest1[0-9a-z]{50,}$")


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


def qr_png(data: str) -> bytes:
    buf = io.BytesIO()
    qrcode.make(data, box_size=8, border=2).save(buf, format="PNG")
    return buf.getvalue()


class App:
    def __init__(self, cfg: Config, db: DB, devtool: Devtool, rates: RateSource):
        self.cfg, self.db, self.devtool, self.rates = cfg, db, devtool, rates
        self.dp = Dispatcher()
        self._net_down: set[int] = set()
        self._fail_count: dict[int, int] = {}
        self._register()

    def lang(self, message: Message) -> str:
        return self.db.user(message.from_user.id)["lang"]

    # --- команды ----------------------------------------------------------
    def _register(self) -> None:
        dp = self.dp

        @dp.message(CommandStart())
        async def start(m: Message) -> None:
            u = self.db.user(m.from_user.id)
            if u["connected_at"] is None and u["wallet"] is None and (m.from_user.language_code or "ru")[:2] not in ("ru", "kk"):
                self.db.set_lang(m.from_user.id, "en")
            await m.answer(t("start", self.lang(m)))

        @dp.message(Command("help"))
        async def help_(m: Message) -> None:
            await m.answer(t("help", self.lang(m)))

        @dp.message(Command("lang"))
        async def lang(m: Message) -> None:
            new = "en" if self.lang(m) == "ru" else "ru"
            self.db.set_lang(m.from_user.id, new)
            await m.answer(t("lang_set", new))

        @dp.message(Command("privacy"))
        async def privacy(m: Message) -> None:
            await m.answer(t("privacy", self.lang(m)))

        @dp.message(Command("accountant"))
        async def accountant(m: Message) -> None:
            await m.answer(t("accountant", self.lang(m)))

        @dp.message(Command("connect"))
        async def connect(m: Message, command: CommandObject) -> None:
            await self.connect(m, command.args or "")

        @dp.message(Command("invoice"))
        async def invoice(m: Message, command: CommandObject) -> None:
            await self.new_invoice(m, command.args or "")

        @dp.message(Command("invoices"))
        async def invoices(m: Message) -> None:
            await self.list_invoices(m)

        @dp.message(Command("report"))
        async def report(m: Message, command: CommandObject) -> None:
            await self.report(m, (command.args or "").strip())

    async def connect(self, m: Message, args: str) -> None:
        lg, uid = self.lang(m), m.from_user.id
        if self.db.user(uid)["wallet"]:
            await m.answer(t("connect_already", lg))
            return
        parts = args.split()
        if not parts:
            await m.answer(t("connect_usage", lg))
            return
        ufvk = parts[0]
        birthday = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
        if not UFVK_RE.match(ufvk):
            await m.answer(t("connect_bad_key", lg))
            return
        try:  # ключ не должен висеть в истории чата
            await m.delete()
        except Exception:  # noqa: BLE001 — удаление не критично
            pass
        await m.answer(t("connect_wait", lg))
        wallet = f"u{uid}"
        try:
            await self.devtool.init_view_only(wallet, ufvk, name=f"tg{uid}", birthday=birthday)
            await self.devtool.sync(wallet)
        except DevtoolError as e:
            shutil.rmtree(self.devtool.wallet_path(wallet), ignore_errors=True)
            await m.answer(t("connect_fail", lg, err=html.escape(str(e))[:300]))
            return
        self.db.set_wallet(uid, wallet)
        await m.answer(t("connect_ok", lg))

    async def new_invoice(self, m: Message, args: str) -> None:
        lg, uid = self.lang(m), m.from_user.id
        user = self.db.user(uid)
        if not user["wallet"]:
            await m.answer(t("need_connect", lg))
            return
        parsed = parse_invoice_args(args)
        if parsed is None:
            await m.answer(t("invoice_usage", lg))
            return
        amount, description = parsed
        try:
            rate = await self.rates.kzt_per_zec()
        except RateError:
            await m.answer(t("rate_fail", lg))
            return
        try:
            address = await self.devtool.new_address(user["wallet"])
        except DevtoolError as e:
            await m.answer(t("node_fail", lg, err=html.escape(str(e))[:200]))
            return
        zat = zat_from_kzt(amount, rate)
        number = self.db.next_number(uid)
        created = now_utc()
        expires = created + INVOICE_TTL
        self.db.add_invoice(uid, number, description, amount, rate, zat, address, created, expires)
        uri = payment_uri(address, zat, memo=number, message=f"{number} {description}"[:120])
        caption = t("invoice_card", lg, number=number, description=html.escape(description), kzt=money(amount),
                    zec=fmt_zec(zat), rate=money(rate), expires=iso(expires)[:16])
        await m.answer_photo(BufferedInputFile(qr_png(uri), f"{number}.png"), caption=caption)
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
        await m.answer_document(
            BufferedInputFile(report_csv(rows).encode("utf-8-sig"), f"income-{period}.csv"),
            caption=t("report_summary", lg, period=period, count=len(rows), zec=fmt_zec(zat), kzt=money(kzt), tax=money(round(kzt * 0.04, 2))),
        )

    # --- наблюдатель ----------------------------------------------------------
    def render(self, ev: Event, lang: str) -> str:
        zec = fmt_zec(ev.zat)
        if ev.kind == "orphan":
            return t("ev_orphan", lang, zec=zec, memo=html.escape(ev.memo or "—"), txid=ev.txid)
        inv = ev.invoice
        if ev.kind == "pending":
            return t("ev_pending", lang, number=inv["number"], zec=zec)
        if ev.kind == "partial":
            return t("ev_partial", lang, number=inv["number"], zec=zec, total=fmt_zec(inv["amount_zat"]),
                     missing=fmt_zec(inv["amount_zat"] - ev.zat))
        text = t("ev_paid", lang, number=inv["number"], description=html.escape(inv["description"]), zec=zec,
                 kzt=money(kzt_from_zat(ev.zat, inv["rate_kzt"])), height=ev.height, txid=ev.txid)
        if ev.kind == "overpaid":
            text += t("ev_overpaid", lang, extra=fmt_zec(ev.zat - inv["amount_zat"]))
        if ev.late:
            text += t("ev_late", lang)
        if ev.memo_mismatch:
            text += t("ev_memo", lang)
        return text

    async def check_user(self, bot: Bot, user) -> None:
        uid, wallet, lang = user["tg_id"], user["wallet"], user["lang"]
        try:
            await self.devtool.sync(wallet)
            txs = await self.devtool.transactions(wallet)
            rate = await self.rates.kzt_per_zec()
        except (DevtoolError, RateError) as e:
            self._fail_count[uid] = self._fail_count.get(uid, 0) + 1
            log.warning("check failed for %s (%s): %s", uid, self._fail_count[uid], e)
            if self._fail_count[uid] == 3 and uid not in self._net_down:
                self._net_down.add(uid)
                await bot.send_message(uid, t("net_down", lang, err=html.escape(str(e))[:150]))
            return
        self._fail_count[uid] = 0
        if uid in self._net_down:
            self._net_down.discard(uid)
            await bot.send_message(uid, t("net_up", lang))
        for ev in process(self.db, uid, txs, rate, now_utc()):
            await bot.send_message(uid, self.render(ev, lang))

    async def watch_forever(self, bot: Bot) -> None:
        while True:
            for user in self.db.connected_users():
                try:
                    await self.check_user(bot, user)
                except Exception:  # noqa: BLE001 — наблюдатель не должен падать
                    log.exception("watcher error for %s", user["tg_id"])
            await asyncio.sleep(self.cfg.poll_seconds)
