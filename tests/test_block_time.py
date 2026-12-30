"""Доход датируется временем блока, а не моментом, когда бот увидел платёж; курс — на время блока."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from zbot.db import DB, iso, now_utc
from zbot.ledger import income_by_month, kzt_from_zat, rate_basis, report_csv
from zbot.rates import Quote, RateSource
from zbot.watcher import process, quotes_for
from zbot.zcash.listtx import TxOutput, WalletTx, parse_block_time, parse_list_tx

USER = 42
RATE_NOW = 320_000.0
RATE_THEN = 250_000.0
ADDR = "utest1inv1"


def mined(txid_char, zat, mined_at, height=100, addr=ADDR):
    return WalletTx(txid=txid_char * 64, mined_height=height, status="mined", mined_at=mined_at,
                    outputs=[TxOutput(index=0, pool="Ironwood", zatoshi=zat, received_by="acc", to_address=addr)])


@pytest.fixture
def db():
    d = DB(":memory:")
    d.set_wallet(USER, "u42")
    return d


def invoice(db, zat=100_000, expires_at=None):
    now = now_utc()
    db.add_invoice(USER, "INV-0001", "Логотип", 300, RATE_NOW, zat, ADDR, now, expires_at or now + timedelta(hours=24))
    return db.invoice_by_address(USER, ADDR)


# --- время блока из вывода devtool -----------------------------------------------------------

def test_parse_block_time_from_devtool_output():
    assert parse_block_time("2026-12-17 9:04:23.0 +00:00:00") == datetime(2026, 12, 17, 9, 4, 23, tzinfo=timezone.utc)
    assert parse_block_time("2026-12-17 14:04:23.0 +05:00:00") == datetime(2026, 12, 17, 9, 4, 23, tzinfo=timezone.utc)
    assert parse_block_time("2026-12-17 09:04:23") == datetime(2026, 12, 17, 9, 4, 23, tzinfo=timezone.utc)
    assert parse_block_time("not a date") is None and parse_block_time("2026-13-40 1:00:00") is None
    text = (Path(__file__).parent / "fixtures" / "list_tx_watch.txt").read_text(encoding="utf-8")
    assert parse_list_tx(text)[0].mined_at == datetime(2026, 12, 17, 9, 4, 23, tzinfo=timezone.utc)


# --- отчёты ------------------------------------------------------------------------------------

def test_reports_use_block_time_and_block_time_rate(db):
    """Платёж попал в блок 30 ноября, а бот увидел его только сейчас: доход — ноябрьский, по курсу ноября."""
    inv = invoice(db)
    block_time = datetime(2026, 11, 30, 23, 50, tzinfo=timezone.utc)
    tx = mined("a", inv["amount_zat"], block_time)
    [ev] = process(db, USER, [tx], RATE_NOW, now_utc(), {tx.txid: Quote(RATE_THEN, "block")})
    assert ev.kind == "paid" and ev.kzt == kzt_from_zat(inv["amount_zat"], RATE_THEN)

    assert db.income(USER, iso(now_utc() - timedelta(days=1)), "2100-01-01 00:00:00") == []  # не «сегодняшний» доход
    [row] = db.income(USER, "2026-11-01 00:00:00", "2026-12-01 00:00:00")
    assert row["paid_at"] == "2026-11-30 23:50:00" and row["rate_kzt"] == RATE_THEN and row["seen_at"] > row["paid_at"]
    assert income_by_month([row]) == {"2026-11": (1, kzt_from_zat(inv["amount_zat"], RATE_THEN))}
    header, line = report_csv([row]).strip().splitlines()
    assert header.endswith(",rate_basis") and line.startswith("2026-11-30 23:50:00,INV-0001,")
    assert line.endswith(",block_time") and rate_basis(row) == "block_time"


def test_rate_at_detection_is_marked_in_row_and_report(db):
    inv = invoice(db)
    tx = mined("b", inv["amount_zat"], datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc))
    process(db, USER, [tx], RATE_NOW, now_utc(), {tx.txid: Quote(RATE_NOW, "detection")})
    [row] = db.income(USER, "2026-11-01 00:00:00", "2026-12-01 00:00:00")
    assert row["rate_source"] == "detection" and row["paid_at"].startswith("2026-11-02")
    assert report_csv([row]).strip().endswith(",detection")
    # старые записи без времени блока — тоже «курс на момент обнаружения»
    assert rate_basis({"seen_at": "2026-12-01 10:00:00", "block_time": None, "rate_source": None}) == "detection"


def test_mempool_payment_gets_block_time_and_rate_when_mined(db):
    inv = invoice(db)
    unmined = WalletTx(txid="c" * 64, status="unmined",
                       outputs=[TxOutput(index=0, pool="Ironwood", zatoshi=inv["amount_zat"], received_by="acc", to_address=ADDR)])
    [ev] = process(db, USER, [unmined], RATE_NOW, now_utc())
    assert ev.kind == "pending"
    block_time = now_utc() - timedelta(minutes=2)
    tx = mined("c", inv["amount_zat"], block_time, height=200)
    [ev] = process(db, USER, [tx], RATE_NOW, now_utc(), {tx.txid: Quote(RATE_THEN, "block")})
    [pay] = db.payments_for_invoice(inv["id"])
    assert ev.kind == "paid" and (pay["height"], pay["block_time"], pay["rate_kzt"], pay["rate_source"]) == (
        200, iso(block_time), RATE_THEN, "block")


def test_late_flag_follows_block_time(db):
    expired = now_utc() - timedelta(hours=2)
    inv = invoice(db, expires_at=expired)
    in_time = mined("d", inv["amount_zat"], expired - timedelta(minutes=5))
    [ev] = process(db, USER, [in_time], RATE_NOW, now_utc())
    assert ev.kind == "paid" and not ev.late  # оплатили вовремя, заметили позже


def test_legacy_caller_without_block_time_still_works(db):
    inv = invoice(db)
    tx = WalletTx(txid="e" * 64, mined_height=5, status="mined",
                  outputs=[TxOutput(index=0, pool="Ironwood", zatoshi=inv["amount_zat"], received_by="acc", to_address=ADDR)])
    process(db, USER, [tx], RATE_NOW, now_utc())
    [row] = db.income(USER, "2000-01-01 00:00:00", "2100-01-01 00:00:00")
    assert row["block_time"] is None and row["paid_at"] == row["seen_at"] and rate_basis(row) == "detection"


# --- курс на время блока -------------------------------------------------------------------------

def rate_source(history_status=200, calls=None) -> RateSource:
    when = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc).timestamp()

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request.url.path)
        if request.url.path.endswith("/simple/price"):
            return httpx.Response(200, json={"zcash": {"kzt": RATE_NOW}})
        assert request.url.params["vs_currency"] == "kzt"
        assert float(request.url.params["from"]) < when < float(request.url.params["to"])
        points = [[(when - 7200) * 1000, 240_000.0], [(when + 600) * 1000, RATE_THEN], [(when + 7200) * 1000, 260_000.0]]
        return httpx.Response(history_status, json={"prices": points})

    return RateSource(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_fresh_block_uses_current_rate(monkeypatch):
    monkeypatch.delenv("FIXED_RATE_KZT", raising=False)
    calls = []
    now = now_utc()
    quote = await rate_source(calls=calls).quote_at(now - timedelta(minutes=30), now)
    assert quote == Quote(RATE_NOW, "block") and all("market_chart" not in c for c in calls)


async def test_old_block_uses_historical_rate(monkeypatch):
    monkeypatch.delenv("FIXED_RATE_KZT", raising=False)
    calls = []
    rates = rate_source(calls=calls)
    when = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc)
    assert await rates.quote_at(when, now_utc()) == Quote(RATE_THEN, "block")  # ближайшая ко времени блока точка
    await rates.quote_at(when + timedelta(minutes=5), now_utc())
    assert sum("market_chart" in c for c in calls) == 1  # тот же час — из кэша


async def test_history_unavailable_falls_back_to_marked_current_rate(monkeypatch):
    monkeypatch.delenv("FIXED_RATE_KZT", raising=False)
    quote = await rate_source(history_status=429).quote_at(datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc), now_utc())
    assert quote == Quote(RATE_NOW, "detection")


async def test_quotes_only_for_payments_not_yet_recorded(db):
    class Rates:
        asked = 0

        async def quote_at(self, when, now):
            self.asked += 1
            return Quote(RATE_THEN, "block")

    inv = invoice(db)
    rates = Rates()
    tx = mined("f", inv["amount_zat"], datetime(2026, 11, 2, tzinfo=timezone.utc))
    unmined = WalletTx(txid="9" * 64, status="unmined", outputs=tx.outputs)
    quotes = await quotes_for(db, USER, [tx, unmined], rates, now_utc())
    assert list(quotes) == [tx.txid] and rates.asked == 1
    process(db, USER, [tx], RATE_NOW, now_utc(), quotes)
    assert await quotes_for(db, USER, [tx], rates, now_utc()) == {} and rates.asked == 1  # курс уже записан
