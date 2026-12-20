"""Основной сценарий и ошибочные случаи: оплата, недоплата, переплата, просрочка, платёж без счёта."""

from datetime import timedelta

import pytest

from zbot.db import DB, now_utc
from zbot.ledger import SeenPayment, invoice_status, kzt_from_zat, report_csv, report_totals, zat_from_kzt
from zbot.watcher import process
from zbot.zcash.listtx import TxOutput, WalletTx

ACC = "20a1f875-9420-43d3-b617-81e252c46a0a"
USER = 42
RATE = 311_750.0


def tx(txid_char, addr, zat, memo=None, height=100, status="mined", change=False):
    return WalletTx(
        txid=txid_char * 64, mined_height=height if status == "mined" else None, status=status,
        outputs=[TxOutput(index=0, pool="Ironwood", zatoshi=zat, is_change=change,
                          received_by=ACC, to_address=addr, memo=memo)],
    )


@pytest.fixture
def db():
    d = DB(":memory:")
    d.set_wallet(USER, "u42")
    return d


def make_invoice(db, addr="utest1inv1", kzt=300, expires_in=timedelta(hours=24)):
    now = now_utc()
    zat = zat_from_kzt(kzt, RATE)
    db.add_invoice(USER, db.next_number(USER), "Логотип", kzt, RATE, zat, addr, now, now + expires_in)
    return db.invoice_by_address(USER, addr)


# --- чистая логика ----------------------------------------------------------

def test_kzt_to_zat_rounds_up():
    zat = zat_from_kzt(300, RATE)
    assert zat == 96_231  # 300 / 311750 * 1e8 = 96230.95… -> вверх
    assert kzt_from_zat(zat, RATE) == pytest.approx(300, abs=0.01)


def test_zero_amount_rejected():
    with pytest.raises(ValueError):
        zat_from_kzt(0, RATE)


@pytest.mark.parametrize(
    "pays,expected",
    [
        ([], "open"),
        ([SeenPayment(1000, None)], "pending"),
        ([SeenPayment(400, 10)], "partial"),
        ([SeenPayment(400, 10), SeenPayment(600, 11)], "paid"),
        ([SeenPayment(1500, 10)], "overpaid"),
    ],
)
def test_invoice_status(pays, expected):
    now = now_utc()
    assert invoice_status(1000, pays, now + timedelta(hours=1), now)[0] == expected


def test_unpaid_invoice_expires():
    now = now_utc()
    assert invoice_status(1000, [], now - timedelta(seconds=1), now)[0] == "expired"


# --- наблюдатель --------------------------------------------------------------

def test_full_payment_with_memo(db):
    inv = make_invoice(db)
    [ev] = process(db, USER, [tx("a", "utest1inv1", inv["amount_zat"], memo=inv["number"])], RATE, now_utc())
    assert ev.kind == "paid" and not ev.memo_mismatch and not ev.late
    assert db.invoice_by_address(USER, "utest1inv1")["status"] == "paid"


def test_repeated_sync_does_not_notify_twice(db):
    inv = make_invoice(db)
    txs = [tx("a", "utest1inv1", inv["amount_zat"], memo=inv["number"])]
    assert len(process(db, USER, txs, RATE, now_utc())) == 1
    assert process(db, USER, txs, RATE, now_utc()) == []


def test_mempool_then_mined(db):
    inv = make_invoice(db)
    [ev1] = process(db, USER, [tx("a", "utest1inv1", inv["amount_zat"], status="unmined")], RATE, now_utc())
    assert ev1.kind == "pending"
    [ev2] = process(db, USER, [tx("a", "utest1inv1", inv["amount_zat"], height=200)], RATE, now_utc())
    assert ev2.kind == "paid" and ev2.height == 200


def test_underpayment_then_topup(db):
    inv = make_invoice(db)
    half = inv["amount_zat"] // 2
    [ev] = process(db, USER, [tx("a", "utest1inv1", half)], RATE, now_utc())
    assert ev.kind == "partial" and ev.zat == half
    rest = inv["amount_zat"] - half
    [ev] = process(db, USER, [tx("a", "utest1inv1", half), tx("b", "utest1inv1", rest)], RATE, now_utc())
    assert ev.kind == "paid"


def test_overpayment(db):
    inv = make_invoice(db)
    [ev] = process(db, USER, [tx("a", "utest1inv1", inv["amount_zat"] + 5000)], RATE, now_utc())
    assert ev.kind == "overpaid"


def test_payment_without_memo_is_flagged(db):
    inv = make_invoice(db)
    [ev] = process(db, USER, [tx("a", "utest1inv1", inv["amount_zat"], memo=None)], RATE, now_utc())
    assert ev.kind == "paid" and ev.memo_mismatch


def test_late_payment_is_flagged(db):
    inv = make_invoice(db, expires_in=timedelta(seconds=-5))
    [ev] = process(db, USER, [tx("a", "utest1inv1", inv["amount_zat"])], RATE, now_utc())
    assert ev.kind == "paid" and ev.late


def test_payment_to_unknown_address_is_orphan(db):
    make_invoice(db)
    [ev] = process(db, USER, [tx("c", "utest1other", 12345)], RATE, now_utc())
    assert ev.kind == "orphan" and ev.invoice is None


def test_change_and_expired_tx_are_ignored(db):
    make_invoice(db)
    txs = [tx("d", "utest1inv1", 999, change=True), tx("e", "utest1inv1", 999, status="expired")]
    assert process(db, USER, txs, RATE, now_utc()) == []


# --- разбор команды /invoice -------------------------------------------------------

@pytest.mark.parametrize(
    "args,expected",
    [
        ("15000 Логотип для кафе", (15000, "Логотип для кафе")),
        ("15 000 Логотип", (15000, "Логотип")),
        ("300₸ правки", (300, "правки")),
        ("500", (500, "—")),
        ("", None),
        ("abc", None),
        ("0 ничего", None),
    ],
)
def test_parse_invoice_args(args, expected):
    from zbot.bot import parse_invoice_args
    assert parse_invoice_args(args) == expected


# --- отчёт о доходах --------------------------------------------------------------

def test_income_report(db):
    inv = make_invoice(db)
    process(db, USER, [tx("a", "utest1inv1", inv["amount_zat"], memo=inv["number"])], RATE, now_utc())
    rows = db.income(USER, "2000-01-01 00:00:00", "2100-01-01 00:00:00")
    zat, kzt = report_totals(rows)
    assert zat == inv["amount_zat"] and kzt == pytest.approx(300, abs=0.01)
    csv_text = report_csv(rows)
    assert "INV-0001" in csv_text and "a" * 64 in csv_text
