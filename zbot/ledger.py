"""Логика счетов и учёта доходов. Чистые функции — их легко тестировать без сети."""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from datetime import datetime

ZAT = 100_000_000


def zat_from_kzt(kzt: int, kzt_per_zec: float) -> int:
    """Сумма счёта в затоши. Округляем вверх, чтобы фрилансер не недополучил."""
    if kzt <= 0:
        raise ValueError("amount must be positive")
    return math.ceil(kzt * ZAT / kzt_per_zec)


def kzt_from_zat(zat: int, kzt_per_zec: float) -> float:
    return round(zat * kzt_per_zec / ZAT, 2)


def fmt_zec(zat: int) -> str:
    return f"{zat / ZAT:.8f}".rstrip("0").rstrip(".") or "0"


@dataclass
class SeenPayment:
    zat: int
    height: int | None  # None — в мемпуле, ещё не в блоке


def invoice_status(amount_zat: int, payments: list[SeenPayment], expires_at: datetime, now: datetime) -> tuple[str, int]:
    """Статус счёта по платежам на его адрес.

    Засчитываем только платежи, попавшие в блок. Возвращает (статус, подтверждённая сумма):
    paid | overpaid | partial | pending | expired | open
    """
    confirmed = sum(p.zat for p in payments if p.height is not None)
    if confirmed > amount_zat:
        return "overpaid", confirmed
    if confirmed == amount_zat:
        return "paid", confirmed
    if confirmed > 0:
        return "partial", confirmed
    if any(p.height is None for p in payments):
        return "pending", 0
    if now > expires_at:
        return "expired", 0
    return "open", 0


FINAL = {"paid", "overpaid"}


REPORT_HEADER = [
    "date_utc", "invoice", "description", "invoice_kzt", "received_zec",
    "rate_kzt_per_zec_at_receipt", "received_kzt_at_receipt", "block_height", "txid",
]


def report_csv(rows: list[dict]) -> str:
    """CSV для бухгалтера / декларации: доход в ₸ по курсу на момент получения."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(REPORT_HEADER)
    for r in rows:
        w.writerow([
            r["seen_at"], r.get("number") or "", r.get("description") or "",
            r.get("amount_kzt") or "", fmt_zec(r["zat"]), r["rate_kzt"],
            kzt_from_zat(r["zat"], r["rate_kzt"]), r["height"], r["txid"],
        ])
    return buf.getvalue()


def report_totals(rows: list[dict]) -> tuple[int, float]:
    return sum(r["zat"] for r in rows), round(sum(kzt_from_zat(r["zat"], r["rate_kzt"]) for r in rows), 2)
