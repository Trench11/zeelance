"""Приватный режим: миграция базы, пул адресов, токен страницы, ретранслятор блоков, приём платежей.

lightwalletd подменён настоящими компактными блоками testnet из web/core/fixtures (публичные данные).
"""

import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from zbot.bot import App, InvoiceError, token_hash
from zbot.config import Config
from zbot.db import DB, iso, now_utc
from zbot.rates import Quote
from zbot.web import CSP, MAX_BODY, WebApi
from zbot.zcash import pbwire
from zbot.zcash.lwd import LwdError, endpoint

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "web" / "core" / "fixtures"
FIXTURE = FIXTURES / "blocks-4765570-4765580.bin"

# Настоящий платёж testnet из web/core/README.md
TXID = "47af71e7a4e4d705308e02626be95ea17ee995d73b30cd54f9a874ad1ce4bfd3"
HEIGHT, BLOCK_TIME, VALUE = 4765575, 1797763131, 96196
ADDRESS = "utest1jgkpaj90fc222mn08ct46gp69ehg7exuz4fpnhlm03uv3zldpyzfz9wh4pcvxwdqxhdy4e3g52n0t3k5mn288gjnejgcgg0au5u0jnxn"
DIV_INDEX = "4615089058"
OTHER_ADDRESS = "utest1lha70973k0d2hx7cg65mnk7uvd7vr05a7508wgku9rzvwxs8xkchnz0kg48zft7vsa506r8qe3mr398ammx3uw2ckcnwxqpjsym52ly0"
RATE = 300_000.0
USER = 42


class FakeLwd:
    """lightwalletd из файла с блоками."""

    def __init__(self, tip=4765580):
        self.raw = {pbwire.block_info(b).height: b for b in pbwire.split_frames(FIXTURE.read_bytes())}
        self.tip_height = tip
        self.calls = 0

    async def tip(self):
        return self.tip_height

    async def blocks(self, start, end):
        self.calls += 1
        if any(h not in self.raw for h in range(start, end + 1)):
            raise LwdError("no such block in the fixture")
        return [self.raw[h] for h in range(start, end + 1)]

    async def block(self, height):
        [raw] = await self.blocks(height, height)
        return pbwire.block_info(raw)

    async def close(self):
        pass


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text))


class FakeRates:
    def __init__(self, source="block"):
        self.source = source

    async def kzt_per_zec(self):
        return RATE

    async def quote_at(self, when, now):
        return Quote(250_000.0, self.source)


class FakeMessage:
    """Сообщение Telegram ровно в том объёме, который нужен обработчикам."""

    def __init__(self, uid):
        self.from_user = SimpleNamespace(id=uid, language_code="ru")
        self.answers = []

    async def answer(self, text, **kwargs):
        self.answers.append((text, kwargs))


def make_app(tmp_path, rates=None) -> App:
    cfg = Config(bot_token="x", network="test", lightwalletd="zecrocks", devtool_cmd=[], wallets_dir=tmp_path,
                 db_path=tmp_path / "bot.sqlite", poll_seconds=20, web_base_url="https://pay.example",
                 web_app_dir=ROOT / "web" / "app", web_pkg_dir=ROOT / "web" / "core" / "pkg")
    return App(cfg, DB(":memory:"), None, rates or FakeRates())


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path)


@pytest.fixture
async def site(app):
    """Приложение + HTTP-клиент + токен страницы пользователя USER."""
    bot, lwd = FakeBot(), FakeLwd()
    client = TestClient(TestServer(WebApi(app, bot, lwd).build()))
    await client.start_server()
    token = app.issue_page_token(USER)
    yield SimpleNamespace(app=app, db=app.db, bot=bot, lwd=lwd, client=client, token=token,
                          auth={"Authorization": f"Bearer {token}"})
    await client.close()


def note(**changes) -> dict:
    """Платёж в том виде, в каком его возвращает scan_blocks."""
    base = {"txid": TXID, "height": HEIGHT, "block_time": BLOCK_TIME, "value": VALUE, "pool": "ironwood",
            "output_index": 0, "address": ADDRESS, "diversifier_index": DIV_INDEX, "scope": "external",
            "is_change": False}
    return base | changes


async def private_invoice(site, zat=VALUE, expires_in=timedelta(hours=24)) -> sqlite3.Row:
    """Пользователь в приватном режиме со счётом на адрес настоящего платежа."""
    resp = await site.client.post("/api/pool", headers=site.auth,
                                  json={"addresses": [{"address": ADDRESS, "diversifier_index": DIV_INDEX}]})
    assert resp.status == 200
    site.bot.sent.clear()
    now = now_utc()
    invoice_id = site.db.add_invoice(USER, "INV-0001", "Логотип", 300, RATE, zat, ADDRESS, now, now + expires_in)
    site.db.pool_assign(ADDRESS, invoice_id)
    return site.db.invoice(invoice_id)


# --- разбор protobuf ------------------------------------------------------------------

def test_pbwire_reads_compact_blocks_from_fixture():
    data = FIXTURE.read_bytes()
    frames = pbwire.split_frames(data)
    infos = [pbwire.block_info(raw) for raw in frames]
    assert [i.height for i in infos] == list(range(4765570, 4765581))
    paid = infos[5]
    assert paid.height == HEIGHT and paid.time == BLOCK_TIME and TXID in paid.txids
    assert all(TXID not in i.txids for i in infos if i.height != HEIGHT)
    assert pbwire.frame(frames) == data  # обратно — байт в байт


def test_pbwire_second_fixture_and_big_file():
    infos = [pbwire.block_info(b) for b in pbwire.split_frames((FIXTURES / "blocks-4755009-4755019.bin").read_bytes())]
    assert "209436330dfd5cbb897bc662de4aa661528555b1012e40b5b79bc751d91691fe" in infos[5].txids
    assert infos[5].height == 4755014
    big = pbwire.split_frames((FIXTURES / "blocks-4765000-4765999.bin").read_bytes())
    assert len(big) == 1000 and pbwire.block_info(big[-1]).height == 4765999


def test_pbwire_varint_and_request_encoding():
    for n in (0, 1, 127, 128, 300, 4765575, 2**32, 2**63):
        encoded = pbwire.varint(n)
        assert pbwire.read_varint(encoded, 0) == (n, len(encoded))
    # BlockRange{start: BlockID{height: 300}, end: BlockID{height: 301}}
    request = pbwire.message((1, pbwire.message((1, 300))), (2, pbwire.message((1, 301))))
    assert request == bytes.fromhex("0a0308ac02120308ad02")
    assert list(pbwire.fields(request)) == [(1, bytes.fromhex("08ac02")), (2, bytes.fromhex("08ad02"))]
    with pytest.raises(ValueError):
        pbwire.split_frames(b"\x05abc")  # обрезанный блок


def test_lightwalletd_endpoint_alias():
    assert endpoint("zecrocks", "test") == "testnet.zec.rocks:443"
    assert endpoint("lwd.example:9067", "test") == "lwd.example:9067"
    with pytest.raises(ValueError):
        endpoint("nonsense", "test")


# --- миграция старой базы ---------------------------------------------------------------

OLD_SCHEMA = """
CREATE TABLE users (tg_id INTEGER PRIMARY KEY, lang TEXT NOT NULL DEFAULT 'ru', wallet TEXT, connected_at TEXT);
CREATE TABLE invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER NOT NULL, number TEXT NOT NULL, description TEXT NOT NULL,
    amount_kzt INTEGER NOT NULL, rate_kzt REAL NOT NULL, amount_zat INTEGER NOT NULL, address TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'open', paid_zat INTEGER NOT NULL DEFAULT 0, late INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL, client_token TEXT, client_chat INTEGER, UNIQUE (tg_id, number));
CREATE TABLE payments (
    txid TEXT NOT NULL, out_index INTEGER NOT NULL, tg_id INTEGER NOT NULL, invoice_id INTEGER, zat INTEGER NOT NULL,
    memo TEXT, address TEXT, height INTEGER, seen_at TEXT NOT NULL, rate_kzt REAL NOT NULL,
    notified INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (txid, out_index));
INSERT INTO users (tg_id, lang, wallet, connected_at) VALUES (7, 'kk', 'u7', '2026-12-18 10:00:00');
INSERT INTO invoices (tg_id, number, description, amount_kzt, rate_kzt, amount_zat, address, status, paid_zat, created_at, expires_at)
    VALUES (7, 'INV-0001', 'Logo', 300, 311750.0, 96231, 'utest1old', 'paid', 96231, '2026-12-18 10:00:00', '2026-12-19 10:00:00');
INSERT INTO payments (txid, out_index, tg_id, invoice_id, zat, memo, address, height, seen_at, rate_kzt, notified)
    VALUES ('aa', 0, 7, 1, 96231, 'INV-0001', 'utest1old', 4755014, '2026-12-18 10:05:00', 311750.0, 0);
"""


def test_migration_of_old_database_keeps_data(tmp_path):
    path = tmp_path / "old.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(OLD_SCHEMA)
    conn.close()

    for _ in range(2):  # повторное открытие ничего не ломает
        db = DB(path)
        user = db.user(7)
        assert (user["mode"], user["page_token_hash"], user["wallet"], user["lang"]) == ("hosted", None, "u7", "kk")
        assert [u["tg_id"] for u in db.connected_users()] == [7]
        [pay] = db.payments_for_invoice(1)
        assert (pay["txid"], pay["zat"], pay["height"], pay["block_time"], pay["rate_source"]) == ("aa", 96231, 4755014, None, None)
        key = [r[1] for r in sorted(db.conn.execute("PRAGMA table_info(payments)"), key=lambda r: r[5]) if r[5]]
        assert key == ["tg_id", "txid", "out_index"]  # ключ платежа стал личным
        assert db.pool_free(7) == 0  # таблица пула создана
        [row] = db.income(7, "2026-12-01 00:00:00", "2027-01-01 00:00:00")
        assert row["paid_at"] == "2026-12-18 10:05:00" and row["number"] == "INV-0001"  # старая запись: дата обнаружения
        db.conn.close()

    db = DB(path)
    # один и тот же (txid, индекс) у двух пользователей больше не конфликтует
    assert db.upsert_payment("aa", 0, 8, None, 5, None, "utest1x", 10, 1.0) is True
    assert db.upsert_payment("aa", 0, 7, 1, 96231, None, "utest1old", 4755014, 1.0) is False


# --- пул адресов и /invoice в приватном режиме --------------------------------------------

async def test_invoice_in_private_mode_takes_pool_addresses_in_order(app):
    db = app.db
    db.set_mode(USER, "private")
    assert db.pool_add(USER, [(ADDRESS, DIV_INDEX), (OTHER_ADDRESS, "4614669829"), (ADDRESS, DIV_INDEX)]) == 2
    first = await app.create_invoice(USER, 15000, "Логотип")
    second = await app.create_invoice(USER, 300, "Правки")
    assert (first["address"], second["address"]) == (ADDRESS, OTHER_ADDRESS)
    assert first["number"] == "INV-0001" and first["amount_zat"] == 5_000_000 and first["client_token"]
    assert db.pool_free(USER) == 0 and db.pool_has(USER, ADDRESS)
    with pytest.raises(InvoiceError) as err:  # пул пуст: просим открыть страницу
        await app.create_invoice(USER, 300, "Ещё")
    assert err.value.key == "private_pool_empty"


async def test_invoice_in_hosted_mode_still_needs_a_wallet(app):
    with pytest.raises(InvoiceError) as err:
        await app.create_invoice(USER, 300, "x")
    assert err.value.key == "need_connect"


def test_pool_rejects_addresses_already_used_elsewhere(app):
    db = app.db
    now = now_utc()
    db.add_invoice(1, "INV-0001", "x", 1, RATE, 1, "utest1taken", now, now)
    assert db.pool_add(USER, [("utest1taken", "1"), (ADDRESS, DIV_INDEX)]) == 1  # адрес чужого счёта не берём
    assert db.pool_add(7, [(ADDRESS, DIV_INDEX)]) == 0  # адрес из чужого пула — тоже
    assert db.pool_free(USER) == 1 and db.pool_free(7) == 0


def test_hosted_watcher_skips_private_users(app):
    db = app.db
    db.set_wallet(1, "u1")
    db.set_wallet(2, "u2")
    db.set_mode(2, "private")
    assert [u["tg_id"] for u in db.connected_users()] == [1]


async def test_private_command_gives_link_and_stores_only_hash(app):
    message = FakeMessage(USER)
    await app.private(message)
    [(text, kwargs)] = message.answers
    link = text.split("\n")[3]
    assert link.startswith("https://pay.example/#t=") and link.endswith("&amp;lang=ru")
    assert kwargs["link_preview_options"].is_disabled is True
    token = link.split("#t=")[1].split("&")[0]
    stored = app.db.user(USER)["page_token_hash"]
    assert stored == token_hash(token) and token not in stored and len(token) >= 40
    assert app.db.user(USER)["mode"] == "hosted"  # режим сменится, когда страница пришлёт адреса

    app.db.pool_add(USER, [(ADDRESS, DIV_INDEX)])
    await app.private(FakeMessage(USER))  # новая ссылка: старый токен не работает, свободные адреса сброшены
    assert app.db.user(USER)["page_token_hash"] != stored
    assert app.db.user_by_token_hash(stored) is None and app.db.pool_free(USER) == 0


async def test_connect_switches_private_user_back_to_hosted(app):
    app.db.set_wallet(USER, "u42")
    app.issue_page_token(USER)
    app.db.set_mode(USER, "private")
    message = FakeMessage(USER)
    await app.connect(message, "")
    user = app.db.user(USER)
    assert user["mode"] == "hosted" and user["page_token_hash"] is None
    assert "Обычный режим" in message.answers[0][0]
    assert [u["tg_id"] for u in app.db.connected_users()] == [USER]


# --- веб-сервер: страница, заголовки, токен -------------------------------------------------

async def test_static_page_and_security_headers(site):
    resp = await site.client.get("/")
    assert resp.status == 200 and resp.headers["Content-Type"].startswith("text/html")
    assert resp.headers["Content-Security-Policy"] == CSP
    assert CSP.startswith("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; "
                          "img-src 'self' data:; style-src 'self'")
    assert "frame-ancestors 'none'" in CSP and resp.headers["X-Frame-Options"] == "DENY"  # страницу нельзя встроить
    assert resp.headers["Strict-Transport-Security"].startswith("max-age=")  # адрес в настройках — https
    assert resp.headers["Referrer-Policy"] == "no-referrer" and resp.headers["X-Content-Type-Options"] == "nosniff"
    html = await resp.text()
    assert "http://" not in html and "https://" not in html  # никаких сторонних скриптов, шрифтов и счётчиков

    for name in ("app.js", "scanner.js", "worker.js", "i18n.js"):
        resp = await site.client.get(f"/{name}")
        assert resp.status == 200 and resp.headers["Content-Type"].startswith("text/javascript"), name
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert (await site.client.get("/style.css")).headers["Content-Type"].startswith("text/css")
    for path in ("/nope.js", "/app.py", "/.env", "/%2e%2e/requirements.txt", "/pkg/%2e%2e%2fapp%2findex.html"):
        resp = await site.client.get(path)
        assert resp.status == 404 and resp.headers["Content-Security-Policy"] == CSP, path


async def test_wasm_package_is_served_with_wasm_type(site):
    if not (site.app.cfg.web_pkg_dir / "zeelance_core_bg.wasm").exists():
        pytest.skip("web/core/pkg is not built (bash web/core/build.sh wasm)")
    resp = await site.client.get("/pkg/zeelance_core_bg.wasm")
    assert resp.status == 200 and resp.headers["Content-Type"] == "application/wasm"
    assert (await site.client.get("/pkg/zeelance_core.js")).headers["Content-Type"].startswith("text/javascript")


async def test_token_auth(site):
    assert (await site.client.get("/api/state")).status == 401
    for header in ("Bearer " + "x" * 43, "Bearer", "Basic " + site.token, site.token):
        resp = await site.client.get("/api/state", headers={"Authorization": header})
        assert resp.status == 401 and await resp.json() == {"error": "unauthorized"}
    assert (await site.client.post("/api/pool", json={"addresses": []})).status == 401
    assert (await site.client.post("/api/notes", json={"notes": [note()]})).status == 401

    resp = await site.client.get("/api/state", headers=site.auth)
    assert resp.status == 200 and resp.headers["Cache-Control"] == "no-store"
    state = await resp.json()
    ref = state.pop("user")  # непрозрачное имя вместо Telegram id (подробно — в test_confirmations.py)
    assert isinstance(ref, str) and len(ref) >= 16 and ref != str(USER)
    assert state == {"mode": "hosted", "lang": "ru", "network": "test", "free_addresses": 0,
                     "tip": 4765580, "min_confirmations": 3, "scan_from": None,
                     "open_invoices": [], "closed_invoices": []}

    site.app.issue_page_token(USER)  # /private ещё раз: прежняя ссылка отозвана
    assert (await site.client.get("/api/state", headers=site.auth)).status == 401
    # в базе нет самого токена
    assert site.token not in json.dumps([tuple(r) for r in site.db.conn.execute("SELECT * FROM users")])


# --- ретранслятор блоков ----------------------------------------------------------------------

async def test_block_relay_returns_exact_framing(site):
    resp = await site.client.get("/api/tip")
    assert await resp.json() == {"height": 4765580}
    resp = await site.client.get("/api/blocks", params={"start": 4765570, "end": 4765580})
    assert resp.status == 200 and resp.headers["Content-Type"] == "application/octet-stream"
    assert await resp.read() == FIXTURE.read_bytes()  # те же байты, что читает scan_blocks
    resp = await site.client.get("/api/blocks", params={"start": 4765575, "end": 4765575})
    assert pbwire.block_info(pbwire.split_frames(await resp.read())[0]).height == HEIGHT

    for params in ({"start": 1, "end": 1001}, {"start": 10, "end": 9}, {"start": 0, "end": 5}, {"start": "x", "end": 5}, {}):
        assert (await site.client.get("/api/blocks", params=params)).status == 400, params
    resp = await site.client.get("/api/blocks", params={"start": 100, "end": 200})  # у «сервера» таких блоков нет
    assert resp.status == 502 and await resp.json() == {"error": "node_unavailable"}


# --- пул адресов через API --------------------------------------------------------------------

async def test_pool_api_validates_and_switches_to_private_mode(site):
    good = {"address": ADDRESS, "diversifier_index": DIV_INDEX}
    bad_bodies = [
        {}, {"addresses": []}, {"addresses": "x"}, {"addresses": [good] * 101},
        {"addresses": [{"address": "u1" + ADDRESS[6:], "diversifier_index": "1"}]},  # адрес основной сети
        {"addresses": [{"address": ADDRESS.upper(), "diversifier_index": "1"}]},
        {"addresses": [{"address": ADDRESS, "diversifier_index": 5}]},
        {"addresses": [{"address": ADDRESS, "diversifier_index": "9" * 28}]},
        {"addresses": [good, "x"]},
    ]
    for body in bad_bodies:
        resp = await site.client.post("/api/pool", headers=site.auth, json=body)
        assert resp.status == 400, body
    assert (await site.client.post("/api/pool", headers=site.auth, data=b"{not json")).status == 400
    assert site.db.user(USER)["mode"] == "hosted" and site.db.pool_free(USER) == 0

    resp = await site.client.post("/api/pool", headers=site.auth, json={
        "addresses": [good, good, {"address": OTHER_ADDRESS, "diversifier_index": "4614669829"}]})
    assert await resp.json() == {"free_addresses": 2, "added": 2}  # повтор пропущен
    assert site.db.user(USER)["mode"] == "private"
    assert len(site.bot.sent) == 1 and "Приватный режим включён" in site.bot.sent[0][1]

    resp = await site.client.post("/api/pool", headers=site.auth, json={"addresses": [good]})
    assert await resp.json() == {"free_addresses": 2, "added": 0}
    assert len(site.bot.sent) == 1  # ничего не добавилось — не беспокоим
    state = await (await site.client.get("/api/state", headers=site.auth)).json()
    assert state["mode"] == "private" and state["free_addresses"] == 2


async def test_request_body_limit(site):
    resp = await site.client.post("/api/pool", headers=site.auth, data=b"{" + b" " * MAX_BODY + b"}")
    assert resp.status == 413


# --- приём платежей от страницы -----------------------------------------------------------------

async def test_note_is_verified_and_marks_invoice_paid_at_block_time(site):
    inv = await private_invoice(site)
    # страница врёт про время — берём его из блока
    resp = await site.client.post("/api/notes", headers=site.auth, json={"notes": [note(block_time=1)]})
    assert resp.status == 200
    [result] = (await resp.json())["results"]
    # вершина — 4765580, платёж в блоке 4765575: шесть подтверждений при трёх нужных
    assert result == {"txid": TXID, "output_index": 0, "height": HEIGHT, "result": "recorded",
                      "confirmations": 6, "needed": 3,
                      "invoice": "INV-0001", "invoice_status": "paid", "final": True}

    inv = site.db.invoice(inv["id"])
    assert (inv["status"], inv["paid_zat"], inv["late"]) == ("paid", VALUE, 0)
    [pay] = site.db.payments_for_invoice(inv["id"])
    block_time = iso(datetime.fromtimestamp(BLOCK_TIME, timezone.utc))
    assert (pay["block_time"], pay["height"], pay["zat"], pay["rate_kzt"], pay["rate_source"]) == (
        block_time, HEIGHT, VALUE, 250_000.0, "block")
    # то же уведомление, что и в обычном режиме, но без замечания о записке
    [(chat, text)] = site.bot.sent
    assert chat == USER and "INV-0001 оплачен" in text and TXID in text and "записке" not in text

    # повторная отправка (страница перепроверяет последние блоки) ничего не дублирует
    resp = await site.client.post("/api/notes", headers=site.auth, json={"notes": [note()]})
    assert (await resp.json())["results"][0]["result"] == "duplicate"
    assert len(site.bot.sent) == 1 and len(site.db.payments_for_invoice(inv["id"])) == 1

    # доход датирован временем блока
    month = block_time[:7]
    rows = site.db.income(USER, f"{month}-01 00:00:00", "2100-01-01 00:00:00")
    assert [r["paid_at"] for r in rows] == [block_time]
    state = await (await site.client.get("/api/state", headers=site.auth)).json()
    assert state["open_invoices"] == [] and state["closed_invoices"][0]["status"] == "paid"


async def test_forged_and_foreign_notes_are_not_recorded(site):
    inv = await private_invoice(site)
    forged = [
        note(txid="ab" * 32),  # такой транзакции в блоке нет
        note(height=HEIGHT + 1),  # транзакция есть, но в другом блоке
        note(height=4765581),  # выше вершины цепочки
        note(address=OTHER_ADDRESS),  # адрес не из пула этого пользователя
        note(scope="internal"),  # сдача самому себе
        note(value=-5), note(txid="xyz"), note(pool="transparent"), "junk",
        note(pool="sapling"),  # у адресов счетов нет получателя Sapling
    ]
    resp = await site.client.post("/api/notes", headers=site.auth, json={"notes": forged})
    assert resp.status == 200
    results = (await resp.json())["results"]
    assert [(r["result"], r["reason"]) for r in results] == [
        ("rejected", "not_in_block"), ("rejected", "not_in_block"), ("rejected", "above_tip"),
        ("ignored", "unknown_address"), ("ignored", "not_external"),
        ("rejected", "bad_note"), ("rejected", "bad_note"), ("rejected", "bad_note"), ("rejected", "bad_note"),
        ("rejected", "bad_note"),
    ]
    assert site.db.invoice(inv["id"])["status"] == "open"
    assert site.db.conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 0
    assert site.bot.sent == []

    for body in ({}, {"notes": []}, {"notes": [note()] * 51}, {"notes": "x"}):
        assert (await site.client.post("/api/notes", headers=site.auth, json=body)).status == 400


async def test_partial_payment_and_node_outage(site):
    inv = await private_invoice(site, zat=VALUE * 2)
    site.lwd.tip_height = 100  # сервер блоков отстал: платёж «выше вершины»
    resp = await site.client.post("/api/notes", headers=site.auth, json={"notes": [note()]})
    assert (await resp.json())["results"][0]["reason"] == "above_tip"

    site.lwd.tip_height = 4765580
    site.lwd.raw.clear()  # блок получить не удалось — страница повторит позже
    resp = await site.client.post("/api/notes", headers=site.auth, json={"notes": [note()]})
    assert resp.status == 502 and site.db.payments_for_invoice(inv["id"]) == []

    site.lwd.__init__()
    resp = await site.client.post("/api/notes", headers=site.auth, json={"notes": [note()]})
    [result] = (await resp.json())["results"]
    assert (result["result"], result["invoice_status"], result["final"]) == ("recorded", "partial", False)
    assert site.db.invoice(inv["id"])["status"] == "partial"
    assert "оплачен частично" in site.bot.sent[0][1]


async def test_other_user_cannot_block_a_payment(site):
    """Чужая страница не может «занять» (txid, индекс): ключ платежа личный."""
    inv = await private_invoice(site)
    stranger_token = site.app.issue_page_token(7)
    stranger = {"Authorization": f"Bearer {stranger_token}"}
    await site.client.post("/api/pool", headers=stranger,
                           json={"addresses": [{"address": OTHER_ADDRESS, "diversifier_index": "1"}]})
    resp = await site.client.post("/api/notes", headers=stranger, json={"notes": [note(address=OTHER_ADDRESS)]})
    assert (await resp.json())["results"][0]["result"] == "recorded"  # это его собственная (ложная) запись

    resp = await site.client.post("/api/notes", headers=site.auth, json={"notes": [note()]})
    assert (await resp.json())["results"][0]["result"] == "recorded"
    assert site.db.invoice(inv["id"])["status"] == "paid"


async def test_late_flag_uses_block_time_not_detection_time(site):
    # счёт истёк час назад, но платёж в блоке был раньше срока: страницу просто открыли поздно
    inv = await private_invoice(site, expires_in=timedelta(hours=-1))
    await site.client.post("/api/notes", headers=site.auth, json={"notes": [note()]})
    inv = site.db.invoice(inv["id"])
    assert (inv["status"], inv["late"]) == ("paid", 0)


async def test_tokens_and_bodies_are_not_logged(site, caplog):
    await private_invoice(site)
    with caplog.at_level(logging.DEBUG):
        await site.client.post("/api/notes", headers=site.auth, json={"notes": [note()]})
        await site.client.post("/api/notes", headers=site.auth, json={"notes": [note(txid="cd" * 32)]})
        await site.client.post("/api/pool", headers=site.auth, data=b"{broken")
        site.lwd.raw.clear()
        await site.client.post("/api/notes", headers=site.auth, json={"notes": [note(output_index=3)]})
        await site.client.get("/api/state", headers={"Authorization": "Bearer " + "z" * 43})
    logged = caplog.text
    for secret in (site.token, TXID, "cd" * 32, ADDRESS, "z" * 43, "broken"):
        assert secret not in logged
