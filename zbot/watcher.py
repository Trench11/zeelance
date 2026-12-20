"""Наблюдатель: сопоставляет входящие платежи со счетами и решает, о чём сообщить фрилансеру."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .db import DB, parse_iso
from .ledger import FINAL, SeenPayment, invoice_status
from .zcash.listtx import WalletTx


@dataclass
class Event:
    kind: str  # pending | paid | overpaid | partial | orphan
    invoice: dict | None
    zat: int
    txid: str
    height: int | None
    memo: str | None = None
    late: bool = False
    memo_mismatch: bool = False


def process(db: DB, tg_id: int, txs: list[WalletTx], rate_kzt: float, now: datetime) -> list[Event]:
    """Сохранить новые входящие и вернуть события для уведомлений. Повторный вызов не дублирует события."""
    touched: dict[int, tuple[str, int | None, str | None]] = {}
    for tx in txs:
        if tx.status == "expired":
            continue
        height = tx.mined_height if tx.status == "mined" else None
        for out in tx.incoming():
            inv = db.invoice_by_address(tg_id, out.to_address) if out.to_address else None
            db.upsert_payment(tx.txid, out.index, tg_id, inv["id"] if inv else None, out.zatoshi,
                              out.memo, out.to_address, height, rate_kzt)
            if inv:
                touched[inv["id"]] = (tx.txid, height, out.memo)

    events: list[Event] = []
    for invoice_id, (txid, height, memo) in touched.items():
        inv = dict(db.conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone())
        if inv["status"] in FINAL:
            continue
        pays = db.payments_for_invoice(invoice_id)
        status, paid = invoice_status(inv["amount_zat"], [SeenPayment(p["zat"], p["height"]) for p in pays],
                                      parse_iso(inv["expires_at"]), now)
        if status == inv["status"] and paid == inv["paid_zat"]:
            continue
        first_seen = min(parse_iso(p["seen_at"]) for p in pays)
        late = first_seen > parse_iso(inv["expires_at"])
        db.update_invoice(invoice_id, status, paid, late)
        if status in {"pending", "paid", "overpaid", "partial"}:
            memos = {p["memo"] for p in pays}
            events.append(Event(status, inv | {"status": status, "paid_zat": paid}, paid or sum(p["zat"] for p in pays),
                                txid, height, memo, late, memo_mismatch=inv["number"] not in memos))

    for p in db.unnotified_orphans(tg_id):
        events.append(Event("orphan", None, p["zat"], p["txid"], p["height"], p["memo"]))
        db.mark_notified(p["txid"], p["out_index"])
    return events
