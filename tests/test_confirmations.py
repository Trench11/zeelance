"""Подтверждения и реорганизации цепочки в обоих режимах, новые поля /api/state, ограничение запросов.

Правило одно: платёж в блоке засчитан, когда блок набрал MIN_CONFIRMATIONS подтверждений
(глубина = вершина − высота + 1). До этого счёт не оплачен, дохода нет, чек заказчику не уходит,
а запись может исчезнуть, если блок выпал из цепочки.
"""

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from test_private_mode import (ADDRESS, DIV_INDEX, HEIGHT, OTHER_ADDRESS, RATE, ROOT, TXID, USER, VALUE, FakeBot,
                               FakeLwd, app, make_app, note, private_invoice, site)  # noqa: F401 — app и site: фикстуры
from zbot.bot import App
from zbot.config import Config, _min_confirmations
from zbot.db import DB, iso, now_utc
from zbot.ledger import SeenPayment, confirmations, invoice_status, is_final
from zbot.rates import Quote
from zbot.texts import LANGS, t
from zbot.watcher import process
from zbot.web import (RELAY_CAPACITY, RELAY_REQUEST_COST, SCAN_MAX_BLOCKS, USER_CAPACITY, TokenBucket, WebApi,
                      scan_from, user_ref)
from zbot.zcash import pbwire
from zbot.zcash.listtx import TxOutput, WalletTx
from zbot.zcash.lwd import LwdError

ADDR = "utest1inv1"
ZAT = 100_000
CLIENT = 777
T0 = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
ALL_TIME = ("2000-01-01 00:00:00", "2100-01-01 00:00:00")


def block_time(height: int) -> datetime:
    return T0 + timedelta(seconds=75 * (height - 100))


def wtx(char, zat=ZAT, height=None, status="mined", addr=ADDR, memo="INV-0001") -> WalletTx:
    """Транзакция, как её показывает кошелёк devtool."""
    mined = status == "mined"
    return WalletTx(txid=char * 64, mined_height=height if mined else None, status=status,
                    mined_at=block_time(height) if mined else None,
                    outputs=[TxOutput(index=0, pool="Orchard", zatoshi=zat, received_by="acc", to_address=addr, memo=memo)])


class Chain:
    """lightwalletd в памяти: высота вершины и txid по высотам."""

    def __init__(self, tip=100):
        self.tip_height, self.txids, self.down, self.block_calls = tip, {}, False, 0

    async def tip(self):
        if self.down:
            raise LwdError("lightwalletd tip unavailable")
        return self.tip_height

    async def block(self, height):
        self.block_calls += 1
        if self.down:
            raise LwdError("lightwalletd blocks unavailable")
        return pbwire.BlockInfo(height, int(block_time(height).timestamp()), frozenset(self.txids.get(height, ())))


class Rates:
    def __init__(self):
        self.quote = 250_000.0

    async def kzt_per_zec(self):
        return RATE

    async def quote_at(self, when, now):
        return Quote(self.quote, "block")


def hosted(tmp_path, min_confirmations=3, chain=None):
    """Обычный режим: кошелёк подменён списком транзакций, lightwalletd — объектом Chain."""
    wallet = SimpleNamespace(txs=[])

    async def sync(name):
        return None

    async def transactions(name):
        return list(wallet.txs)

    cfg = Config(bot_token="x", network="test", lightwalletd="zecrocks", devtool_cmd=[], wallets_dir=tmp_path,
                 db_path=tmp_path / "bot.sqlite", poll_seconds=20, web_base_url="https://pay.example",
                 min_confirmations=min_confirmations)
    chain = chain if chain is not None else Chain()
    application = App(cfg, DB(":memory:"), SimpleNamespace(sync=sync, transactions=transactions), Rates(), chain)
    db = application.db
    db.set_wallet(USER, "u42")
    now = now_utc()
    invoice_id = db.add_invoice(USER, "INV-0001", "Логотип", 300, RATE, ZAT, ADDR, now, now + timedelta(hours=24))
    db.set_client_chat(invoice_id, CLIENT)
    bot = FakeBot()

    def texts(chat=USER):
        return [text for to, text in bot.sent if to == chat]

    return SimpleNamespace(app=application, db=db, bot=bot, chain=chain, wallet=wallet, invoice_id=invoice_id,
                           texts=texts, cycle=lambda: application.watch_once(bot),
                           invoice=lambda: db.invoice(invoice_id), pays=lambda: db.payments_for_invoice(invoice_id),
                           income=lambda: db.income(USER, *ALL_TIME))


# --- чистая логика ------------------------------------------------------------------------------

def test_depth_and_finality_rules():
    assert [confirmations(100, tip) for tip in (99, 100, 101, 102)] == [0, 1, 2, 3]  # глубина = вершина − высота + 1
    assert confirmations(None, 100) == 0 and confirmations(100, None) is None
    assert [is_final(100, tip, 3) for tip in (None, 100, 101, 102, 500)] == [False, False, False, True, True]
    assert is_final(100, None, 1) and is_final(100, 100, 1)  # одно подтверждение: вершина не нужна
    assert not is_final(None, 500, 1)  # мемпул не засчитывается никогда

    now = now_utc()
    later = now + timedelta(hours=1)
    assert invoice_status(1000, [SeenPayment(1000, 100, final=False)], later, now) == ("pending", 0)
    assert invoice_status(1000, [SeenPayment(1000, 100, final=True)], later, now) == ("paid", 1000)
    assert invoice_status(1000, [SeenPayment(400, 100, True), SeenPayment(600, 101, False)], later, now) == ("partial", 400)
    assert invoice_status(1000, [SeenPayment(1000, 100, False)], now - timedelta(hours=1), now) == ("pending", 0)


def test_min_confirmations_setting(monkeypatch):
    monkeypatch.delenv("MIN_CONFIRMATIONS", raising=False)
    assert _min_confirmations() == 3 and Config.__dataclass_fields__["min_confirmations"].default == 3
    monkeypatch.setenv("MIN_CONFIRMATIONS", "10")
    assert _min_confirmations() == 10
    for bad in ("0", "-1", "three", "2.5", "100000"):
        monkeypatch.setenv("MIN_CONFIRMATIONS", bad)
        with pytest.raises(SystemExit):
            _min_confirmations()


def test_new_texts_exist_in_three_languages():
    for lang in LANGS:
        seen = t("ev_seen", lang, number="INV-0001", zec="0.001", height=100, have=1, need=3)
        assert "INV-0001" in seen and "100" in seen and "1" in seen and "3" in seen
        for key in ("ev_dropped", "ev_dropped_unmined"):
            assert "INV-0001" in t(key, lang, number="INV-0001", zec="0.001", height=100, txid="ab" * 32)
    texts = {lang: t("ev_seen", lang, number="N", zec="1", height=1, have=1, need=3) for lang in LANGS}
    assert len(set(texts.values())) == 3  # перевод есть на каждом языке, а не запасной русский


# --- обычный режим: наблюдатель идёт за кошельком ---------------------------------------------------

async def test_depth_one_is_seen_once_and_depth_n_is_paid_exactly_once(tmp_path):
    env = hosted(tmp_path)
    env.wallet.txs = [wtx("a", height=100)]

    await env.cycle()  # вершина 100: одно подтверждение из трёх
    [seen] = env.texts()
    assert "INV-0001" in seen and "блоке 100" in seen and "1 из 3" in seen and "оплачен" not in seen
    inv, [pay] = env.invoice(), env.pays()
    assert (inv["status"], inv["paid_zat"], pay["final"], pay["height"]) == ("pending", 0, 0, 100)  # счёт не закрыт
    assert env.income() == [] and env.texts(CLIENT) == []  # ни дохода, ни чека заказчику

    await env.cycle()  # тот же блок: повторного сообщения нет
    env.chain.tip_height = 101
    await env.cycle()  # два подтверждения: всё ещё ждём, молча
    assert len(env.texts()) == 1 and env.invoice()["status"] == "pending" and env.income() == []

    env.chain.tip_height = 102
    await env.cycle()  # три подтверждения
    [_, paid] = env.texts()
    assert "INV-0001 оплачен" in paid and "Блок: 100" in paid and "a" * 64 in paid
    inv, [pay] = env.invoice(), env.pays()
    assert (inv["status"], inv["paid_zat"], pay["final"]) == ("paid", ZAT, 1)
    [row] = env.income()
    assert row["paid_at"] == iso(block_time(100)) and row["rate_kzt"] == 250_000.0
    [receipt] = env.texts(CLIENT)
    assert "INV-0001" in receipt and "a" * 64 in receipt

    for tip in (102, 103, 200):  # дальше — тишина
        env.chain.tip_height = tip
        await env.cycle()
    assert len(env.texts()) == 2 and len(env.texts(CLIENT)) == 1 and len(env.income()) == 1


@pytest.mark.parametrize("fate", ["unmined", "expired", "absent"])
async def test_payment_that_left_the_chain_before_final_is_retracted(tmp_path, fate):
    env = hosted(tmp_path)
    env.chain.txids[100] = {"a" * 64}
    env.wallet.txs = [wtx("a", height=100)]
    await env.cycle()
    assert len(env.texts()) == 1 and env.invoice()["status"] == "pending"

    # блок 100 заменён другим: транзакция вернулась в мемпул, истекла или пропала из кошелька
    env.chain.tip_height, env.chain.txids[100] = 101, set()
    env.wallet.txs = {"unmined": [wtx("a", status="unmined")], "expired": [wtx("a", status="expired")], "absent": []}[fate]
    await env.cycle()
    if fate == "absent":  # судим по блоку, а не по кошельку: отзываем, только когда транзакции нет два прохода подряд
        assert len(env.texts()) == 1 and len(env.pays()) == 1
        await env.cycle()
    [_, dropped] = env.texts()
    assert "выпал из цепочки" in dropped and "INV-0001" in dropped and "a" * 64 in dropped and "100" in dropped
    inv = env.invoice()
    assert inv["paid_zat"] == 0 and env.income() == [] and env.texts(CLIENT) == []
    if fate == "unmined":  # транзакция снова ждёт блока: счёт в том же состоянии, что и при платеже из мемпула
        [pay] = env.pays()
        assert (inv["status"], pay["height"], pay["final"], pay["block_time"]) == ("pending", None, 0, None)
    else:  # платежа больше нет: счёт снова открыт
        assert inv["status"] == "open" and env.pays() == []

    await env.cycle()
    assert len(env.texts()) == 2  # об одном и том же дважды не пишем

    # та же транзакция попала в другой блок: записывается заново и проходит весь путь
    env.chain.tip_height, env.chain.txids[105] = 105, {"a" * 64}
    env.wallet.txs = [wtx("a", height=105)]
    await env.cycle()
    assert "блоке 105" in env.texts()[2] and "1 из 3" in env.texts()[2] and env.invoice()["status"] == "pending"
    env.chain.tip_height = 107
    await env.cycle()
    assert "INV-0001 оплачен" in env.texts()[3] and "Блок: 105" in env.texts()[3]
    [row] = env.income()
    assert (row["height"], row["paid_at"]) == (105, iso(block_time(105)))
    assert len(env.texts()) == 4 and len(env.texts(CLIENT)) == 1


async def test_payment_missing_from_the_wallet_but_still_in_its_block_stays(tmp_path):
    """Кошелёк пересоздали с поздней датой рождения: транзакции в его выводе нет, а в блоке она есть."""
    env = hosted(tmp_path)
    env.chain.txids[100] = {"a" * 64}
    env.wallet.txs = [wtx("a", height=100)]
    await env.cycle()
    env.wallet.txs = []
    env.chain.tip_height = 101
    await env.cycle()
    assert len(env.texts()) == 1 and env.invoice()["status"] == "pending" and len(env.pays()) == 1

    env.chain.down = True  # узел молчит: ничего не засчитываем и ничего не отзываем
    await env.cycle()
    assert len(env.texts()) == 1 and len(env.pays()) == 1
    env.chain.down = False

    env.chain.tip_height = 102
    await env.cycle()  # блок на месте и достаточно глубоко
    assert "INV-0001 оплачен" in env.texts()[1] and env.invoice()["status"] == "paid"


async def test_height_change_before_final_updates_block_time_and_rate(tmp_path):
    env = hosted(tmp_path)
    env.wallet.txs = [wtx("a", height=100)]
    await env.cycle()
    [pay] = env.pays()
    assert (pay["height"], pay["rate_kzt"], pay["block_time"]) == (100, 250_000.0, iso(block_time(100)))

    # реорганизация: та же транзакция теперь в блоке 101, курс на время нового блока другой
    env.app.rates.quote = 260_000.0
    env.chain.tip_height = 101
    env.wallet.txs = [wtx("a", height=101)]
    await env.cycle()
    [pay] = env.pays()
    assert (pay["height"], pay["rate_kzt"], pay["block_time"], pay["final"]) == (101, 260_000.0, iso(block_time(101)), 0)
    assert len(env.texts()) == 1  # «платёж в блоке» — один раз на платёж

    env.chain.tip_height = 102
    await env.cycle()  # у блока 101 только два подтверждения
    assert env.invoice()["status"] == "pending"
    env.chain.tip_height = 103
    await env.cycle()
    assert "Блок: 101" in env.texts()[1] and env.income()[0]["rate_kzt"] == 260_000.0

    # засчитанная запись курс больше не меняет
    env.app.rates.quote = 999_999.0
    await env.cycle()
    assert env.income()[0]["rate_kzt"] == 260_000.0


async def test_without_the_tip_payments_are_recorded_but_nothing_is_final(tmp_path):
    env = hosted(tmp_path)
    env.chain.down = True
    env.wallet.txs = [wtx("a", height=100)]
    await env.cycle()
    await env.cycle()
    [pay] = env.pays()
    assert (pay["height"], pay["final"]) == (100, 0) and env.texts() == [] and env.income() == []
    assert env.invoice()["status"] == "pending"

    env.chain.down, env.chain.tip_height = False, 110  # узел вернулся, блок уже глубоко: сразу «оплачен»
    await env.cycle()
    [paid] = env.texts()
    assert "INV-0001 оплачен" in paid and env.invoice()["status"] == "paid"


async def test_one_confirmation_behaves_as_before(tmp_path):
    """MIN_CONFIRMATIONS=1: платёж в блоке сразу засчитан, даже если высота сети неизвестна."""
    for chain in (Chain(), None):
        env = hosted(tmp_path, min_confirmations=1, chain=chain)
        if chain is None:
            env.app.lwd = None
        else:
            chain.down = True
        env.wallet.txs = [wtx("a", height=100)]
        await env.cycle()
        await env.cycle()
        [paid] = env.texts()
        assert "INV-0001 оплачен" in paid and env.invoice()["status"] == "paid"
        assert env.pays()[0]["final"] == 1 and len(env.income()) == 1 and len(env.texts(CLIENT)) == 1


async def test_mempool_then_shallow_block_then_final(tmp_path):
    env = hosted(tmp_path)
    env.wallet.txs = [wtx("a", status="unmined")]
    await env.cycle()
    assert "замечен в сети" in env.texts()[0] and env.invoice()["status"] == "pending"
    env.chain.tip_height = 101
    env.wallet.txs = [wtx("a", height=101)]
    await env.cycle()
    assert "блоке 101" in env.texts()[1] and "1 из 3" in env.texts()[1]
    env.chain.tip_height = 103
    await env.cycle()
    assert "INV-0001 оплачен" in env.texts()[2] and len(env.texts()) == 3 and len(env.texts(CLIENT)) == 1


async def test_mempool_payment_that_expired_is_removed(tmp_path):
    env = hosted(tmp_path)
    env.wallet.txs = [wtx("a", status="unmined")]
    await env.cycle()
    env.wallet.txs = [wtx("a", status="expired")]
    await env.cycle()
    await env.cycle()
    [_, gone] = env.texts()
    assert "не попал в блок" in gone and "INV-0001" in gone
    assert env.invoice()["status"] == "open" and env.pays() == [] and env.income() == []


async def test_partial_and_orphan_payments_wait_for_confirmations_too(tmp_path):
    env = hosted(tmp_path)
    env.wallet.txs = [wtx("a", zat=ZAT // 2, height=100), wtx("b", zat=5000, height=100, addr="utest1other", memo=None)]
    await env.cycle()
    [seen] = env.texts()  # о платеже без счёта молчим, пока он не засчитан
    assert "1 из 3" in seen and env.invoice()["status"] == "pending" and env.income() == []

    env.chain.tip_height = 102
    await env.cycle()
    texts = env.texts()[1:]
    assert len(texts) == 2 and any("оплачен частично" in x for x in texts) and any("без счёта" in x for x in texts)
    assert (env.invoice()["status"], env.invoice()["paid_zat"]) == ("partial", ZAT // 2)
    assert "INV-0001" in env.texts(CLIENT)[0] and len(env.income()) == 2

    env.wallet.txs.append(wtx("c", zat=ZAT // 2, height=103))  # доплата: сначала «в блоке», потом «оплачен»
    env.chain.tip_height = 103
    await env.cycle()
    assert "блоке 103" in env.texts()[3] and env.invoice()["status"] == "partial"
    env.chain.tip_height = 105
    await env.cycle()
    assert "INV-0001 оплачен" in env.texts()[4] and len(env.texts()) == 5 and env.invoice()["paid_zat"] == ZAT


async def test_user_who_left_hosted_mode_is_confirmed_by_block_checks(tmp_path):
    """Платёж записан кошельком, потом пользователь ушёл в приватный режим: кошелёк больше не
    опрашивается, и подтверждения бот досчитывает по блокам."""
    env = hosted(tmp_path)
    env.chain.txids[100] = {"a" * 64}
    env.wallet.txs = [wtx("a", height=100)]
    await env.cycle()
    env.db.set_mode(USER, "private")
    env.wallet.txs = []  # кошелёк на сервере для него больше ничего не значит
    assert env.db.connected_users() == [] and env.db.users_with_unconfirmed() == [USER]

    env.chain.tip_height = 101
    await env.cycle()
    assert env.invoice()["status"] == "pending" and len(env.texts()) == 1
    env.chain.tip_height = 102
    await env.cycle()
    assert "INV-0001 оплачен" in env.texts()[1] and "записке" not in env.texts()[1]
    assert env.db.users_with_unconfirmed() == []
    calls = env.chain.block_calls
    await env.cycle()
    assert env.chain.block_calls == calls  # проверять больше нечего — блоки не запрашиваем


def test_process_without_confirmation_arguments_is_final_at_once():
    """Старый вызов process(...) без высоты сети (scripts/e2e_testnet.py) работает как раньше."""
    db = DB(":memory:")
    now = now_utc()
    db.add_invoice(USER, "INV-0001", "x", 300, RATE, ZAT, ADDR, now, now + timedelta(hours=1))
    [ev] = process(db, USER, [wtx("a", height=100)], RATE, now)
    assert ev.kind == "paid" and db.payments_for_invoice(1)[0]["final"] == 1
    # а с тремя подтверждениями и без высоты сети — только запись
    db.add_invoice(USER, "INV-0002", "x", 300, RATE, ZAT, "utest1inv2", now, now + timedelta(hours=1))
    assert process(db, USER, [wtx("b", height=100, addr="utest1inv2")], RATE, now, min_confirmations=3) == []
    assert db.payments_for_invoice(2)[0]["final"] == 0 and len(db.income(USER, *ALL_TIME)) == 1


# --- миграция базы ---------------------------------------------------------------------------------

BEFORE_CONFIRMATIONS = """
CREATE TABLE users (tg_id INTEGER PRIMARY KEY, lang TEXT NOT NULL DEFAULT 'ru', wallet TEXT, connected_at TEXT,
    mode TEXT NOT NULL DEFAULT 'hosted', page_token_hash TEXT);
CREATE TABLE invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER NOT NULL, number TEXT NOT NULL, description TEXT NOT NULL,
    amount_kzt INTEGER NOT NULL, rate_kzt REAL NOT NULL, amount_zat INTEGER NOT NULL, address TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'open', paid_zat INTEGER NOT NULL DEFAULT 0, late INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL, client_token TEXT, client_chat INTEGER, UNIQUE (tg_id, number));
CREATE TABLE payments (
    txid TEXT NOT NULL, out_index INTEGER NOT NULL, tg_id INTEGER NOT NULL, invoice_id INTEGER, zat INTEGER NOT NULL,
    memo TEXT, address TEXT, height INTEGER, seen_at TEXT NOT NULL, rate_kzt REAL NOT NULL,
    notified INTEGER NOT NULL DEFAULT 0, block_time TEXT, rate_source TEXT, PRIMARY KEY (tg_id, txid, out_index));
INSERT INTO users (tg_id, wallet) VALUES (7, 'u7');
INSERT INTO invoices (tg_id, number, description, amount_kzt, rate_kzt, amount_zat, address, status, paid_zat, created_at, expires_at)
    VALUES (7, 'INV-0001', 'Logo', 300, 311750.0, 96231, 'utest1old', 'paid', 96231, '2026-12-18 10:00:00', '2026-12-19 10:00:00'),
           (7, 'INV-0002', 'Site', 300, 311750.0, 96231, 'utest1new', 'pending', 0, '2026-12-18 11:00:00', '2026-12-19 11:00:00');
INSERT INTO payments (txid, out_index, tg_id, invoice_id, zat, address, height, seen_at, rate_kzt, block_time, rate_source)
    VALUES ('aa', 0, 7, 1, 96231, 'utest1old', 4755014, '2026-12-18 10:05:00', 311750.0, '2026-12-18 10:04:00', 'block'),
           ('bb', 0, 7, 2, 96231, 'utest1new', NULL, '2026-12-18 11:05:00', 311750.0, NULL, NULL);
"""


def test_migration_marks_existing_mined_payments_final(tmp_path):
    path = tmp_path / "before.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(BEFORE_CONFIRMATIONS)
    conn.close()
    for _ in range(2):  # повторное открытие ничего не меняет
        db = DB(path)
        rows = {r["txid"]: r for r in db.conn.execute("SELECT * FROM payments")}
        assert (rows["aa"]["final"], rows["bb"]["final"]) == (1, 0)  # платёж в блоке засчитан, мемпул — нет
        assert rows["aa"]["seen_notified"] == 0
        [income] = db.income(7, *ALL_TIME)  # история не изменилась
        assert income["txid"] == "aa" and income["paid_at"] == "2026-12-18 10:04:00"
        assert db.invoice(1)["status"] == "paid" and db.invoice(1)["created_height"] is None
        db.conn.close()

    # незасчитанный платёж, записанный уже новой версией, повторное открытие базы не засчитывает
    db = DB(path)
    db.upsert_payment("cc", 0, 7, 2, 5, None, "utest1new", 4755020, 1.0, final=False)
    db.conn.close()
    db = DB(path)
    assert db.conn.execute("SELECT final FROM payments WHERE txid = 'cc'").fetchone()[0] == 0


def test_migration_from_the_oldest_schema_keeps_final_through_the_rekey(tmp_path):
    from test_private_mode import OLD_SCHEMA

    path = tmp_path / "old.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(OLD_SCHEMA)
    conn.close()
    db = DB(path)
    [pay] = db.payments_for_invoice(1)
    assert (pay["txid"], pay["height"], pay["final"]) == ("aa", 4755014, 1)
    assert len(db.income(7, *ALL_TIME)) == 1


# --- приватный режим: страница сообщает, бот досчитывает подтверждения сам --------------------------

async def state_of(site_) -> dict:
    return await (await site_.client.get("/api/state", headers=site_.auth)).json()


async def post_notes(site_, *notes) -> list[dict]:
    resp = await site_.client.post("/api/notes", headers=site_.auth, json={"notes": list(notes)})
    assert resp.status == 200
    return (await resp.json())["results"]


async def test_private_payment_is_seen_then_finalised_by_the_watcher_without_the_page(site):
    inv = await private_invoice(site)
    site.db.set_client_chat(inv["id"], CLIENT)
    site.app.lwd = site.lwd  # в боте клиент lightwalletd один на веб-сервер и наблюдателя
    site.lwd.tip_height = HEIGHT  # блок с платежом — на вершине: одно подтверждение

    [result] = await post_notes(site, note())
    assert result == {"txid": TXID, "output_index": 0, "height": HEIGHT, "result": "recorded",
                      "confirmations": 1, "needed": 3,
                      "invoice": "INV-0001", "invoice_status": "pending", "final": False}
    [(chat, seen)] = site.bot.sent
    assert chat == USER and "INV-0001" in seen and f"блоке {HEIGHT}" in seen and "1 из 3" in seen
    assert site.db.invoice(inv["id"])["status"] == "pending" and site.db.income(USER, *ALL_TIME) == []

    state = await state_of(site)
    [open_inv] = state["open_invoices"]
    assert state["min_confirmations"] == 3 and state["closed_invoices"] == []
    assert (open_inv["status"], open_inv["paid_zat"], open_inv["pending_zat"], open_inv["pending_confirmations"]) == (
        "pending", 0, VALUE, 1)

    [again] = await post_notes(site, note())  # страница перепроверила последние блоки
    assert (again["result"], again["final"], again["confirmations"]) == ("duplicate", False, 1)
    assert len(site.bot.sent) == 1

    # дальше страница не нужна: считает наблюдатель
    site.lwd.tip_height = HEIGHT + 1
    await site.app.watch_once(site.bot)
    assert len(site.bot.sent) == 1
    assert (await state_of(site))["open_invoices"][0]["pending_confirmations"] == 2

    site.lwd.tip_height = HEIGHT + 2
    await site.app.watch_once(site.bot)
    paid = [text for chat, text in site.bot.sent if chat == USER][1]
    assert "INV-0001 оплачен" in paid and TXID in paid and "записке" not in paid
    assert [chat for chat, _ in site.bot.sent] == [USER, USER, CLIENT]  # чек заказчику — только теперь
    assert site.db.invoice(inv["id"])["status"] == "paid" and len(site.db.income(USER, *ALL_TIME)) == 1
    state = await state_of(site)
    [closed] = state["closed_invoices"]
    assert state["open_invoices"] == []
    assert (closed["status"], closed["paid_zat"], closed["pending_zat"], closed["pending_confirmations"]) == (
        "paid", VALUE, 0, None)

    await site.app.watch_once(site.bot)
    [late] = await post_notes(site, note())
    assert (late["result"], late["final"], late["confirmations"]) == ("duplicate", True, 3)
    assert len(site.bot.sent) == 3  # «оплачен» — ровно один раз


async def test_private_payment_whose_block_was_replaced_is_retracted_and_recordable_again(site):
    inv = await private_invoice(site)
    site.app.lwd = site.lwd
    site.lwd.tip_height = HEIGHT
    await post_notes(site, note())
    block_with_payment = site.lwd.raw[HEIGHT]

    site.lwd.raw.pop(HEIGHT)  # блок получить не удалось: ничего не меняем, ждём следующего прохода
    site.lwd.tip_height = HEIGHT + 1
    await site.app.watch_once(site.bot)
    assert len(site.bot.sent) == 1 and len(site.db.payments_for_invoice(inv["id"])) == 1

    site.lwd.raw[HEIGHT] = site.lwd.raw[HEIGHT - 1]  # на этой высоте теперь другой блок, без нашей транзакции
    await site.app.watch_once(site.bot)  # первый такой ответ узла ещё ничего не отзывает
    assert len(site.bot.sent) == 1 and len(site.db.payments_for_invoice(inv["id"])) == 1
    await site.app.watch_once(site.bot)
    [_, (chat, dropped)] = site.bot.sent
    assert chat == USER and "выпал из цепочки" in dropped and "INV-0001" in dropped and TXID in dropped
    inv_now = site.db.invoice(inv["id"])
    assert (inv_now["status"], inv_now["paid_zat"]) == ("open", 0)
    assert site.db.payments_for_invoice(inv["id"]) == [] and site.db.income(USER, *ALL_TIME) == []
    [open_inv] = (await state_of(site))["open_invoices"]
    assert (open_inv["status"], open_inv["pending_zat"], open_inv["pending_confirmations"]) == ("open", 0, None)
    await site.app.watch_once(site.bot)
    assert len(site.bot.sent) == 2

    # транзакция попала в следующий блок, страница нашла её там
    site.lwd.raw[HEIGHT + 1] = block_with_payment
    [result] = await post_notes(site, note(height=HEIGHT + 1))
    assert (result["result"], result["confirmations"], result["final"]) == ("recorded", 1, False)
    assert "1 из 3" in site.bot.sent[2][1]
    site.lwd.tip_height = HEIGHT + 3
    await site.app.watch_once(site.bot)
    assert "INV-0001 оплачен" in site.bot.sent[3][1] and len(site.bot.sent) == 4
    [pay] = site.db.payments_for_invoice(inv["id"])
    assert (pay["height"], pay["final"]) == (HEIGHT + 1, 1) and site.db.invoice(inv["id"])["status"] == "paid"


async def test_private_recheck_does_nothing_while_the_node_is_down(site):
    inv = await private_invoice(site)
    site.app.lwd = site.lwd
    site.lwd.tip_height = HEIGHT
    await post_notes(site, note())

    async def down():
        raise LwdError("lightwalletd tip unavailable")

    working, site.lwd.tip = site.lwd.tip, down
    await site.app.watch_once(site.bot)
    assert len(site.bot.sent) == 1 and site.db.payments_for_invoice(inv["id"])[0]["final"] == 0
    state = await state_of(site)  # высота неизвестна: глубину не выдумываем
    assert state["tip"] is None and state["open_invoices"][0]["pending_zat"] == VALUE
    assert state["open_invoices"][0]["pending_confirmations"] is None

    site.lwd.tip, site.lwd.tip_height = working, HEIGHT + 5
    await site.app.watch_once(site.bot)
    assert site.db.invoice(inv["id"])["status"] == "paid" and len(site.bot.sent) == 2


async def test_page_report_of_a_deep_enough_block_finalises_a_waiting_payment(site):
    """Страница прислала платёж ещё раз, когда блок уже достаточно глубоко: наблюдателя ждать не нужно."""
    inv = await private_invoice(site)
    site.lwd.tip_height = HEIGHT + 1
    [first] = await post_notes(site, note())
    assert (first["confirmations"], first["final"]) == (2, False)
    site.lwd.tip_height = HEIGHT + 2
    [second] = await post_notes(site, note())
    assert (second["result"], second["confirmations"], second["invoice_status"], second["final"]) == (
        "duplicate", 3, "paid", True)
    assert site.db.invoice(inv["id"])["status"] == "paid" and len(site.bot.sent) == 2


async def test_recheck_leaves_a_row_that_moved_while_the_block_was_being_fetched(site):
    """Наблюдатель запросил блок старой высоты, а страница тем временем сообщила о платеже в новом блоке:
    запись уже про другой блок, удалять её по ответу о старом нельзя."""
    inv = await private_invoice(site)
    site.app.lwd = site.lwd
    site.lwd.tip_height = HEIGHT
    await post_notes(site, note())
    block_with_payment = site.lwd.raw[HEIGHT]
    site.lwd.raw[HEIGHT] = site.lwd.raw[HEIGHT - 1]  # старый блок заменён
    site.lwd.raw[HEIGHT + 1] = block_with_payment
    site.lwd.tip_height = HEIGHT + 1
    fetch = site.lwd.block

    async def block_while_the_page_reports(height):
        info = await fetch(height)
        if height == HEIGHT:
            await post_notes(site, note(height=HEIGHT + 1))
        return info

    site.lwd.block = block_while_the_page_reports
    await site.app.watch_once(site.bot)
    site.lwd.block = fetch
    [pay] = site.db.payments_for_invoice(inv["id"])
    assert (pay["height"], pay["final"]) == (HEIGHT + 1, 0)
    assert not any("выпал" in text for _, text in site.bot.sent)

    site.lwd.tip_height = HEIGHT + 3
    await site.app.watch_once(site.bot)
    assert site.db.invoice(inv["id"])["status"] == "paid"


# --- свои счета, выставленные в обычном режиме (C2) ---------------------------------------------------

async def test_notes_for_a_hosted_invoice_address_are_accepted_after_switching_to_private(site):
    now = now_utc()
    site.db.set_wallet(USER, "u42")
    hosted_invoice = site.db.add_invoice(USER, "INV-0001", "Логотип", 300, RATE, VALUE, ADDRESS, now, now + timedelta(hours=24))
    resp = await site.client.post("/api/pool", headers=site.auth,
                                  json={"addresses": [{"address": OTHER_ADDRESS, "diversifier_index": "1"}]})
    assert resp.status == 200 and site.db.user(USER)["mode"] == "private"
    assert not site.db.pool_has(USER, ADDRESS) and site.db.connected_users() == []  # за счётом следит только страница
    site.bot.sent.clear()

    stranger = {"Authorization": f"Bearer {site.app.issue_page_token(7)}"}  # чужой счёт — по-прежнему не свой адрес
    resp = await site.client.post("/api/notes", headers=stranger, json={"notes": [note()]})
    assert (await resp.json())["results"][0] == {"txid": TXID, "output_index": 0, "height": HEIGHT,
                                                 "result": "ignored", "reason": "unknown_address"}

    [result] = await post_notes(site, note())
    assert (result["result"], result["invoice"], result["invoice_status"], result["final"]) == (
        "recorded", "INV-0001", "paid", True)
    assert site.db.invoice(hosted_invoice)["status"] == "paid" and "INV-0001 оплачен" in site.bot.sent[0][1]


async def test_payment_already_recorded_by_the_wallet_is_not_counted_twice_when_the_page_reports_it(site):
    """Платёж засчитал кошелёк в обычном режиме, потом страница нашла его же в старых блоках (scan_from)."""
    now = now_utc()
    site.db.set_wallet(USER, "u42")
    invoice_id = site.db.add_invoice(USER, "INV-0001", "Логотип", 300, RATE, VALUE * 2, ADDRESS, now, now + timedelta(hours=24))
    from_wallet = WalletTx(txid=TXID, mined_height=HEIGHT, status="mined", mined_at=T0, outputs=[
        TxOutput(index=0, pool="Ironwood", zatoshi=VALUE, received_by="acc", to_address=ADDRESS, memo="INV-0001")])
    [ev] = process(site.db, USER, [from_wallet], RATE, now, tip=HEIGHT + 5, min_confirmations=3)
    assert ev.kind == "partial"
    await site.client.post("/api/pool", headers=site.auth,
                           json={"addresses": [{"address": OTHER_ADDRESS, "diversifier_index": "1"}]})
    site.bot.sent.clear()

    [result] = await post_notes(site, note())
    assert (result["result"], result["invoice_status"], result["final"]) == ("duplicate", "partial", False)
    [pay] = site.db.payments_for_invoice(invoice_id)
    assert (pay["zat"], pay["memo"], pay["block_time"]) == (VALUE, "INV-0001", iso(T0))  # запись кошелька не тронута
    assert site.db.invoice(invoice_id)["paid_zat"] == VALUE and len(site.db.income(USER, *ALL_TIME)) == 1
    assert site.bot.sent == []


async def test_sapling_notes_are_rejected(site):
    inv = await private_invoice(site)
    [result] = await post_notes(site, note(pool="sapling"))
    assert result == {"result": "rejected", "reason": "bad_note"}
    assert site.db.payments_for_invoice(inv["id"]) == [] and site.bot.sent == []
    for pool in ("orchard", "ironwood"):
        [result] = await post_notes(site, note(pool=pool))
        assert result["result"] in ("recorded", "duplicate")


# --- scan_from ---------------------------------------------------------------------------------------

def test_scan_from_rules():
    now = now_utc()
    tip = 4_765_580

    def inv(height, age=timedelta(0)):
        return {"created_height": height, "created_at": iso(now - age)}

    assert scan_from([], tip, now) is None
    assert scan_from([inv(4_765_500)], tip, now) == 4_765_499  # блок перед тем, в котором счёт выставили
    assert scan_from([inv(4_765_500), inv(4_765_400), inv(4_765_550)], tip, now) == 4_765_399  # самый старый счёт
    assert scan_from([inv(tip - 50_000)], tip, now) == tip - SCAN_MAX_BLOCKS == tip - 20_000  # не глубже 20 000
    assert scan_from([inv(5)], None, now) == 4 and scan_from([inv(1)], None, now) == 1
    # высота не записана: оценка по времени создания, 75 секунд на блок, с запасом в сторону прошлого
    hour = scan_from([inv(None, timedelta(hours=1))], tip, now)
    assert hour < tip - 3600 // 75 and tip - hour < 300
    day = scan_from([inv(None, timedelta(hours=24))], tip, now)
    assert day < tip - 86400 // 75 and tip - day < 2500
    assert scan_from([inv(None, timedelta(days=60))], tip, now) == tip - 20_000
    assert scan_from([inv(None, timedelta(hours=1))], None, now) is None  # нет ни высоты счёта, ни вершины


async def test_state_exposes_scan_from_for_open_invoices_only(site):
    db, now, tip = site.db, now_utc(), 4765580
    assert (await state_of(site))["scan_from"] is None

    def add(number, address, height, created=now, expires=now + timedelta(hours=24)):
        return db.add_invoice(USER, number, "x", 300, RATE, 1000, address, created, expires, created_height=height)

    add("INV-0001", "utest1a", 4765500)
    assert (await state_of(site))["scan_from"] == 4765499
    old = add("INV-0002", "utest1b", 4765000)
    assert (await state_of(site))["scan_from"] == 4764999
    db.update_invoice(old, "paid", 1000, False)  # закрытый счёт искать незачем
    assert (await state_of(site))["scan_from"] == 4765499

    # счёт, просроченный недавно, ещё ищем (оплатить могли вовремя); просроченный давно — нет
    add("INV-0003", "utest1c", 4765300, created=now - timedelta(hours=30), expires=now - timedelta(hours=6))
    assert (await state_of(site))["scan_from"] == 4765299
    add("INV-0004", "utest1d", 4700000, created=now - timedelta(days=9), expires=now - timedelta(days=8))
    assert (await state_of(site))["scan_from"] == 4765299

    add("INV-0005", "utest1e", tip - 90_000)
    assert (await state_of(site))["scan_from"] == tip - 20_000
    add("INV-0006", "utest1f", 4765100)  # чужие счета на ответ не влияют
    db.conn.execute("UPDATE invoices SET tg_id = 7 WHERE number IN ('INV-0005', 'INV-0006')")
    db.conn.commit()
    assert (await state_of(site))["scan_from"] == 4765299

    # счёт из старой базы, без высоты: оценка по времени создания
    db.conn.execute("DELETE FROM invoices")
    db.conn.commit()
    add("INV-0007", "utest1g", None, created=now - timedelta(hours=2))
    estimate = (await state_of(site))["scan_from"]
    assert tip - 400 < estimate < tip - 7200 // 75


async def test_invoice_records_the_chain_tip_in_both_modes(tmp_path):
    lwd = FakeLwd()
    application = make_app(tmp_path)
    application.lwd = lwd
    db = application.db
    db.set_mode(USER, "private")
    db.pool_add(USER, [(ADDRESS, DIV_INDEX), (OTHER_ADDRESS, "2")])
    first = await application.create_invoice(USER, 300, "private")
    assert first["created_height"] == 4765580

    async def down():
        raise LwdError("lightwalletd tip unavailable")

    lwd.tip = down  # узел замолчал: берём последнюю известную высоту (она только ниже настоящей)
    second = await application.create_invoice(USER, 300, "private again")
    assert second["created_height"] == 4765580

    fresh = make_app(tmp_path)  # высота неизвестна совсем: счёт всё равно выставляется
    fresh.lwd = lwd
    fresh.db.set_mode(USER, "private")
    fresh.db.pool_add(USER, [(ADDRESS, DIV_INDEX)])
    assert (await fresh.create_invoice(USER, 300, "no tip"))["created_height"] is None

    async def new_address(wallet):
        return "utest1hosted"

    hosted_app = make_app(tmp_path)  # обычный режим: адрес от devtool, высота — от того же lightwalletd
    hosted_app.lwd, hosted_app.devtool = FakeLwd(tip=4765570), SimpleNamespace(new_address=new_address)
    hosted_app.db.set_wallet(USER, "u42")
    assert (await hosted_app.create_invoice(USER, 300, "hosted"))["created_height"] == 4765570


# --- непрозрачное имя пользователя ------------------------------------------------------------------

async def test_user_ref_is_opaque_and_stable_across_token_rotation(site):
    first = (await state_of(site))["user"]
    assert isinstance(first, str) and re.fullmatch(r"[0-9a-f]{16,}", first) and first != str(USER)

    new_token = site.app.issue_page_token(USER)  # /private ещё раз: токен другой, пользователь тот же
    assert (await site.client.get("/api/state", headers=site.auth)).status == 401
    resp = await site.client.get("/api/state", headers={"Authorization": f"Bearer {new_token}"})
    assert (await resp.json())["user"] == first

    other = await site.client.get("/api/state", headers={"Authorization": f"Bearer {site.app.issue_page_token(7)}"})
    assert (await other.json())["user"] not in (first, "7")

    api = WebApi(site.app, site.bot, site.lwd)
    assert user_ref(api._ref_key, USER) == first  # зависит только от токена бота и Telegram id
    assert site.app.cfg.bot_token.encode() != api._ref_key and site.app.cfg.bot_token not in first
    assert user_ref(b"another bot", USER) != first


# --- ограничение запросов и заголовки ------------------------------------------------------------------

class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class AnyBlocks(FakeLwd):
    """Отдаёт любой диапазон (содержимое блоков здесь не важно) и считает обращения к узлу."""

    async def blocks(self, start, end):
        self.calls += 1
        return [b"\x10\x01"] * (end - start + 1)


@pytest.fixture
async def limited(app):
    clock, lwd, bot = Clock(), AnyBlocks(), FakeBot()
    api = WebApi(app, bot, lwd, clock=clock)
    client = TestClient(TestServer(api.build()))
    await client.start_server()
    token = app.issue_page_token(USER)
    yield SimpleNamespace(app=app, api=api, clock=clock, lwd=lwd, client=client, auth={"Authorization": f"Bearer {token}"})
    await client.close()


def test_token_bucket():
    clock = Clock()
    bucket = TokenBucket(10, 2.0, clock)
    assert [bucket.take(4), bucket.take(4)] == [0.0, 0.0]
    assert bucket.take(4) == pytest.approx(1.0)  # не хватает двух единиц: это секунда
    assert bucket.take(2) == 0.0 and bucket.take(1) == pytest.approx(0.5)
    clock.now += 100
    assert bucket.take(10) == 0.0 and bucket.take(1) > 0  # запас не растёт выше ёмкости


async def test_relay_lets_one_catch_up_through_and_throttles_hammering(limited):
    # одна страница навёрстывает 20 000 блоков пачками по 500: ограничение её не касается
    for i in range(40):
        resp = await limited.client.get("/api/blocks", params={"start": 1 + 500 * i, "end": 500 * (i + 1)})
        assert resp.status == 200, i
    assert limited.lwd.calls == 40

    statuses = []
    for i in range(60):  # дальше — тот же поток без пауз, максимальными пачками
        resp = await limited.client.get("/api/blocks", params={"start": 1, "end": 1000})
        statuses.append(resp.status)
    allowed = statuses.count(200)
    assert statuses == [200] * allowed + [429] * (60 - allowed)
    assert allowed == (RELAY_CAPACITY - 40 * (500 + RELAY_REQUEST_COST)) // (1000 + RELAY_REQUEST_COST) == 20
    assert limited.lwd.calls == 40 + allowed  # отказанные запросы до чужого сервера не доходят
    assert await resp.json() == {"error": "rate_limited"} and int(resp.headers["Retry-After"]) >= 1
    assert resp.headers["Cache-Control"] == "no-store" and "Content-Security-Policy" in resp.headers

    limited.api._relay.tokens = 0  # запас общий: высота сети тоже по нему
    resp = await limited.client.get("/api/tip")
    assert resp.status == 429 and await resp.json() == {"error": "rate_limited"}
    assert (await limited.client.get("/api/blocks", params={"start": 5, "end": 1})).status == 400  # ошибка в запросе — не 429
    assert (await limited.client.get("/api/state", headers=limited.auth)).status == 200  # запросы по токену — отдельно

    limited.clock.now += 30  # запас пополняется со временем
    assert (await limited.client.get("/api/tip")).status == 200
    assert (await limited.client.get("/api/blocks", params={"start": 1, "end": 1000})).status == 200
    assert (await limited.client.get("/api/blocks", params={"start": 1, "end": 1000})).status == 429


async def test_authenticated_endpoints_have_a_per_user_limit(limited):
    for i in range(USER_CAPACITY):
        resp = await limited.client.get("/api/state", headers=limited.auth)
        assert resp.status == 200, i
    resp = await limited.client.get("/api/state", headers=limited.auth)
    assert resp.status == 429 and await resp.json() == {"error": "rate_limited"} and "Retry-After" in resp.headers
    resp = await limited.client.post("/api/notes", headers=limited.auth, json={"notes": [note()]})
    assert resp.status == 429

    other = {"Authorization": f"Bearer {limited.app.issue_page_token(7)}"}  # у другого пользователя свой запас
    assert (await limited.client.get("/api/state", headers=other)).status == 200
    assert (await limited.client.get("/api/state")).status == 401  # без токена — отказ, а не 429
    assert list(limited.api._user_buckets) == [USER, 7]  # запас заводится только для настоящих токенов
    assert (await limited.client.get("/api/tip")).status == 200  # ретранслятор — отдельный запас

    limited.clock.now += 1
    assert [(await limited.client.get("/api/state", headers=limited.auth)).status for _ in range(5)] == [200] * 4 + [429]


async def test_hsts_only_when_the_base_url_is_https(tmp_path, site):
    resp = await site.client.get("/api/tip")  # в этих тестах WEB_BASE_URL — https://pay.example
    assert resp.headers["Strict-Transport-Security"].startswith("max-age=")
    assert "frame-ancestors 'none'" in resp.headers["Content-Security-Policy"]

    cfg = Config(bot_token="x", network="test", lightwalletd="zecrocks", devtool_cmd=[], wallets_dir=tmp_path,
                 db_path=tmp_path / "bot.sqlite", poll_seconds=20, web_base_url="http://localhost:8080",
                 web_app_dir=ROOT / "web" / "app", web_pkg_dir=ROOT / "web" / "core" / "pkg")
    client = TestClient(TestServer(WebApi(App(cfg, DB(":memory:"), None, None), FakeBot(), FakeLwd()).build()))
    await client.start_server()
    try:
        for path in ("/", "/api/tip"):
            resp = await client.get(path)
            assert resp.status == 200 and "Strict-Transport-Security" not in resp.headers
            assert "frame-ancestors 'none'" in resp.headers["Content-Security-Policy"]
    finally:
        await client.close()


async def test_web_api_shares_the_lightwalletd_of_the_app(tmp_path):
    application = make_app(tmp_path)
    application.lwd = FakeLwd()
    api = WebApi(application, FakeBot())
    assert api.lwd is application.lwd and not api._own_lwd  # общий клиент веб-сервер не закрывает
    explicit = FakeLwd()
    assert WebApi(application, FakeBot(), explicit).lwd is explicit
