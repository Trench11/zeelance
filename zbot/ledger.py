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
    final: bool | None = None  # набрал ли нужное число подтверждений; None — достаточно попасть в блок

    @property
    def counted(self) -> bool:
        return self.height is not None and (self.final is None or self.final)


def invoice_status(amount_zat: int, payments: list[SeenPayment], expires_at: datetime, now: datetime) -> tuple[str, int]:
    """Статус счёта по платежам на его адрес.

    Засчитываем только платежи, набравшие подтверждения. Возвращает (статус, засчитанная сумма):
    paid | overpaid | partial | pending | expired | open.
    pending — платёж замечен (в мемпуле или в свежем блоке), но ещё не засчитан.
    """
    confirmed = sum(p.zat for p in payments if p.counted)
    if confirmed > amount_zat:
        return "overpaid", confirmed
    if confirmed == amount_zat:
        return "paid", confirmed
    if confirmed > 0:
        return "partial", confirmed
    if any(not p.counted for p in payments):
        return "pending", 0
    if now > expires_at:
        return "expired", 0
    return "open", 0


def confirmations(height: int | None, tip: int | None) -> int | None:
    """Глубина блока с платежом: 1 — блок на вершине цепочки, 0 — платёж ещё не в блоке. None — вершина неизвестна."""
    if height is None:
        return 0
    if tip is None:
        return None
    return max(tip - height + 1, 0)


def is_final(height: int | None, tip: int | None, min_confirmations: int) -> bool:
    """Достаточно ли подтверждений, чтобы засчитать платёж. При одном подтверждении вершина не нужна."""
    if height is None:
        return False
    if min_confirmations <= 1:
        return True
    return tip is not None and tip - height + 1 >= min_confirmations


FINAL = {"paid", "overpaid"}


REPORT_HEADER = [
    "date_utc", "invoice", "description", "invoice_kzt", "received_zec",
    "rate_kzt_per_zec_at_receipt", "received_kzt_at_receipt", "block_height", "txid", "rate_basis",
]


def paid_at(row: dict) -> str:
    """Дата дохода: время блока; у старых записей без него — момент, когда бот увидел платёж."""
    return row.get("block_time") or row["seen_at"]


def rate_basis(row: dict) -> str:
    """block_time — курс на время блока; detection — курс на момент обнаружения платежа ботом."""
    return "block_time" if row.get("block_time") and row.get("rate_source") == "block" else "detection"


def report_csv(rows: list[dict]) -> str:
    """CSV для бухгалтера / декларации: доход в ₸, дата — время блока, в последней колонке — какой взят курс."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(REPORT_HEADER)
    for r in rows:
        w.writerow([
            paid_at(r), r.get("number") or "", r.get("description") or "",
            r.get("amount_kzt") or "", fmt_zec(r["zat"]), r["rate_kzt"],
            kzt_from_zat(r["zat"], r["rate_kzt"]), r["height"], r["txid"], rate_basis(r),
        ])
    return buf.getvalue()


def report_totals(rows: list[dict]) -> tuple[int, float]:
    return sum(r["zat"] for r in rows), round(sum(kzt_from_zat(r["zat"], r["rate_kzt"]) for r in rows), 2)


TAX_RATE = 0.04  # самозанятый / ИП на упрощёнке, базовая ставка (НК РК 2026)


def income_by_month(rows: list[dict]) -> dict[str, tuple[int, float]]:
    """{'2026-12': (кол-во, сумма ₸ по курсу на момент получения)}"""
    out: dict[str, tuple[int, float]] = {}
    for r in rows:
        month = paid_at(r)[:7]
        n, kzt = out.get(month, (0, 0.0))
        out[month] = (n + 1, round(kzt + kzt_from_zat(r["zat"], r["rate_kzt"]), 2))
    return out


def tax_csv(period: str, months: dict[str, tuple[int, float]], rate: float = TAX_RATE) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["period", "month", "payments", "income_kzt"])
    for month, (n, kzt) in sorted(months.items()):
        w.writerow([period, month, n, f"{kzt:.2f}"])
    total = round(sum(k for _, k in months.values()), 2)
    w.writerow([period, "TOTAL", sum(n for n, _ in months.values()), f"{total:.2f}"])
    w.writerow([period, f"TAX_{rate * 100:g}%", "", f"{total * rate:.2f}"])
    return buf.getvalue()
