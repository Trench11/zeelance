"""Наблюдатель: сопоставляет входящие платежи со счетами и решает, о чём сообщить фрилансеру.

Общий путь для обоих режимов: в обычном платежи приходят из view-only кошелька devtool,
в приватном — со страницы пользователя (после проверки по блоку, см. web.py).

Подтверждения. Платёж в блоке засчитывается (final), когда блок набрал MIN_CONFIRMATIONS подтверждений:
глубина = вершина − высота + 1. До этого запись есть, но в статус счёта, доход и чек заказчику она
не попадает. Незасчитанная запись может исчезнуть: блок выпал из цепочки, транзакция истекла.
  * обычный режим — запись повторяет то, что показывает кошелёк (follow_wallet + process);
  * приватный — бот сам перечитывает блок на записанной высоте (recheck_blocks), страница для этого не нужна.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from .db import DB, iso, parse_iso
from .ledger import FINAL, SeenPayment, confirmations, invoice_status, is_final, kzt_from_zat, paid_at
from .rates import Quote, RateSource
from .zcash.listtx import WalletTx
from .zcash.lwd import LwdError


@dataclass
class Event:
    kind: str  # pending | seen | paid | overpaid | partial | orphan | dropped
    invoice: dict | None
    zat: int
    txid: str
    height: int | None
    memo: str | None = None
    late: bool = False
    memo_mismatch: bool = False
    kzt: float | None = None  # сумма в ₸ по курсам самих платежей (как в отчёте)
    confirmations: int | None = None  # seen: сколько подтверждений у блока сейчас
    needed: int | None = None  # seen: сколько нужно, чтобы засчитать платёж


async def quotes_for(db: DB, tg_id: int, txs: list[WalletTx], rates: RateSource, now: datetime) -> dict[str, Quote]:
    """Курс на время блока для платежей, которых ещё нет в базе на этой высоте (остальным он уже записан)."""
    quotes: dict[str, Quote] = {}
    for tx in txs:
        if (tx.status == "mined" and tx.mined_at and tx.incoming()
                and db.payment_needs_quote(tg_id, tx.txid, tx.mined_height)):
            quotes[tx.txid] = await rates.quote_at(tx.mined_at, now)
    return quotes


def process(db: DB, tg_id: int, txs: list[WalletTx], rate_kzt: float, now: datetime,
            quotes: dict[str, Quote] | None = None, check_memo: bool = True,
            tip: int | None = None, min_confirmations: int = 1) -> list[Event]:
    """Сохранить новые входящие и вернуть события для уведомлений. Повторный вызов не дублирует события.

    rate_kzt — текущий курс (для платежей без времени блока), quotes — курс на время блока по txid.
    check_memo=False — записка недоступна (страница видит только компактные блоки), не сверяем её.
    tip — высота сети; без неё при min_confirmations > 1 платежи записываются, но не засчитываются.
    """
    touched: set[int] = set()
    for tx in txs:
        if tx.status == "expired":
            continue
        height = tx.mined_height if tx.status == "mined" else None
        quote = (quotes or {}).get(tx.txid) if height is not None else None
        block_time = iso(tx.mined_at) if height is not None and tx.mined_at else None
        final = is_final(height, tip, min_confirmations)
        for out in tx.incoming():
            inv = db.invoice_by_address(tg_id, out.to_address) if out.to_address else None
            db.upsert_payment(tx.txid, out.index, tg_id, inv["id"] if inv else None, out.zatoshi,
                              out.memo, out.to_address, height, quote.rate if quote else rate_kzt,
                              block_time, quote.source if quote else None, final=final)
            if inv:
                touched.add(inv["id"])
    return settle(db, touched, now, check_memo, tip, min_confirmations) + orphan_events(db, tg_id)


def settle(db: DB, invoice_ids: Iterable[int], now: datetime, check_memo: bool = True,
           tip: int | None = None, min_confirmations: int = 1) -> list[Event]:
    """Пересчитать статусы счетов по их платежам. Событие — только когда что-то изменилось."""
    events: list[Event] = []
    for invoice_id in sorted(set(invoice_ids)):
        row = db.invoice(invoice_id)
        if row is None or row["status"] in FINAL:
            continue
        inv = dict(row)
        pays = [dict(p) for p in db.payments_for_invoice(invoice_id)]
        counted = [p for p in pays if p["final"]]
        waiting = [p for p in pays if not p["final"]]
        status, paid = invoice_status(inv["amount_zat"], [SeenPayment(p["zat"], p["height"], bool(p["final"])) for p in pays],
                                      parse_iso(inv["expires_at"]), now)
        if status == "expired":  # платежей не осталось: просрочку показываем по сроку, в базе её не храним
            status = "open"
        if status != inv["status"] or paid != inv["paid_zat"]:
            # просрочка считается по времени блока, а не по тому, когда платёж заметили
            basis = counted or pays
            late = bool(basis) and min(parse_iso(paid_at(p)) for p in basis) > parse_iso(inv["expires_at"])
            db.update_invoice(invoice_id, status, paid, late)
            inv |= {"status": status, "paid_zat": paid, "late": int(late)}
            if status in {"paid", "overpaid", "partial"}:
                last = max(counted, key=lambda p: (p["height"], p["seen_at"]))
                kzt = round(sum(kzt_from_zat(p["zat"], p["rate_kzt"]) for p in counted), 2)
                events.append(Event(status, inv, paid, last["txid"], last["height"], last["memo"], late,
                                    memo_mismatch=check_memo and inv["number"] not in {p["memo"] for p in pays}, kzt=kzt))
            elif status == "pending" and all(p["height"] is None for p in waiting):
                # платёж только в мемпуле; о платеже в свежем блоке сообщает событие seen ниже
                first = waiting[0]
                events.append(Event("pending", inv, sum(p["zat"] for p in waiting), first["txid"], None, first["memo"], late))
        if min_confirmations > 1 and tip is not None:
            for p in waiting:  # «платёж в блоке, k из N» — один раз на платёж
                depth = confirmations(p["height"], tip)
                if p["height"] is not None and not p["seen_notified"] and 1 <= depth < min_confirmations:
                    events.append(Event("seen", inv, p["zat"], p["txid"], p["height"], p["memo"],
                                        confirmations=depth, needed=min_confirmations))
                    db.mark_seen(p["tg_id"], p["txid"], p["out_index"])
    return events


def orphan_events(db: DB, tg_id: int) -> list[Event]:
    """Засчитанные платежи без счёта, о которых ещё не сообщали."""
    events: list[Event] = []
    for p in db.unnotified_orphans(tg_id):
        events.append(Event("orphan", None, p["zat"], p["txid"], p["height"], p["memo"]))
        db.mark_notified(tg_id, p["txid"], p["out_index"])
    return events


def follow_wallet(db: DB, tg_id: int, txs: list[WalletTx]) -> tuple[list[dict], list[dict]]:
    """Обычный режим: незасчитанные записи повторяют то, что кошелёк показывает сейчас.

    Транзакция в блоке — высоту и глубину обновит process. Снова в мемпуле — запись теряет высоту.
    Истекла — запись удаляется. Возвращает (выпавшие записи, записи с высотой, которых в выводе
    кошелька нет вовсе): вторые вызывающий сверяет с блоком, см. recheck_blocks.
    """
    by_txid = {tx.txid: tx for tx in txs}
    dropped: list[dict] = []
    absent: list[dict] = []
    for row in db.nonfinal_payments(tg_id):
        p = dict(row)
        tx = by_txid.get(p["txid"])
        if tx is None:
            if p["height"] is not None:
                absent.append(p)
            continue
        if tx.status == "unmined" and p["height"] is not None:
            db.unmine_payment(tg_id, p["txid"], p["out_index"])
            dropped.append(p)
        elif tx.status == "expired":
            db.delete_payment(tg_id, p["txid"], p["out_index"])
            dropped.append(p)
    return dropped, absent


def drop_events(db: DB, rows: list[dict], now: datetime, check_memo: bool = True,
                tip: int | None = None, min_confirmations: int = 1) -> list[Event]:
    """События о платежах, которые уже убраны из учёта (выпали из цепочки или истекли), и новые статусы их счетов."""
    events: list[Event] = []
    for p in rows:
        inv = db.invoice(p["invoice_id"]) if p["invoice_id"] else None
        if inv is not None and inv["status"] not in FINAL:
            events.append(Event("dropped", dict(inv), p["zat"], p["txid"], p["height"], p["memo"]))
    return events + settle(db, {p["invoice_id"] for p in rows if p["invoice_id"]}, now, check_memo, tip, min_confirmations)


MISSES_TO_DROP = 2  # столько проходов подряд транзакции не должно быть в блоке, чтобы платёж отозвали


async def recheck_blocks(db: DB, tg_id: int, rows: list[dict], lwd, tip: int, min_confirmations: int,
                         now: datetime, check_memo: bool = False, misses: dict | None = None) -> list[Event]:
    """Сверить незасчитанные платежи с блоками на их высотах (публичные данные, ключ не нужен).

    Транзакция на месте и блок достаточно глубоко — платёж засчитан. Транзакции в блоке больше нет —
    запись удаляется: если платёж окажется в другом блоке, страница или кошелёк сообщат о нём заново.
    Блок получить не удалось — записи этой высоты ждут следующего прохода.

    misses — счётчик вызывающего (живёт между проходами): запись удаляется, только когда транзакции
    не оказалось в блоке MISSES_TO_DROP проходов подряд. Один ответ отстающего узла за серверным
    адресом lightwalletd иначе отзывал бы настоящий платёж, а страница о нём второй раз не сообщит.
    Без счётчика запись удаляется сразу.
    """
    blocks: dict[int, object] = {}
    gone: list[dict] = []
    touched: set[int] = set()
    for p in rows:
        height = p["height"]
        if height is None or height > tip:
            continue
        if height not in blocks:
            try:
                blocks[height] = await lwd.block(height)
            except LwdError:
                blocks[height] = None
        block = blocks[height]
        if block is None:
            continue
        # Пока ждали блок, запись могла измениться (страница сообщила о платеже на другой высоте):
        # и удаляем, и засчитываем, только если она всё ещё на проверенной высоте.
        seen_key = (tg_id, p["txid"], p["out_index"], height)
        if p["txid"] not in block.txids:
            if misses is not None:
                misses[seen_key] = misses.get(seen_key, 0) + 1
                if misses[seen_key] < MISSES_TO_DROP:
                    continue
                del misses[seen_key]
            if db.delete_payment(tg_id, p["txid"], p["out_index"], height):
                gone.append(p)
            continue
        if misses is not None:
            misses.pop(seen_key, None)
        if is_final(height, tip, min_confirmations):
            db.finalize_payment(tg_id, p["txid"], p["out_index"], height)
        if p["invoice_id"]:
            touched.add(p["invoice_id"])
    events = drop_events(db, gone, now, check_memo, tip, min_confirmations)
    return events + settle(db, touched, now, check_memo, tip, min_confirmations) + orphan_events(db, tg_id)
