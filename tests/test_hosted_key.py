"""Обычный режим: ключ просмотра не попадает в аргументы devtool, сообщение с ключом честно
удаляется (или бот честно говорит, что не смог), /connect и /disconnect не мешают друг другу.

devtool подменён скриптом, который записывает свои аргументы и stdin. Ключ в тестах выдуманный.
"""

import asyncio
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import DeleteMessage, SendMessage
from aiogram.types import Chat, Message, Update, User

import zbot.bot as botmod
import zbot.zcash.devtool as devtoolmod
from zbot.bot import App, secret_kind, token_hash, try_delete
from zbot.config import Config
from zbot.db import DB, iso, now_utc
from zbot.texts import LANGS, t
from zbot.zcash.devtool import Devtool, DevtoolError

ROOT = Path(__file__).resolve().parent.parent
USER, OTHER = 42, 77
KEY = "uviewtest1" + "fakekeyfortests0123456789" * 3  # не настоящий ключ, только похож по форме
SEED = "abandon ability able about above absent absorb abstract absurd abuse access accident"
SPEND = "secret-extended-key-test1" + "qpzry9x8gf2tvdw0s3jn54khce6mua7l" * 2
RATE = 300_000.0

FAKE_DEVTOOL = r'''
"""Подмена zcash-devtool: пишет в журнал аргументы и stdin, ведёт себя как настоящий в нужном объёме."""
import json, pathlib, sys, time

log, args = pathlib.Path(sys.argv[1]), sys.argv[2:]
flags = log.parent
stdin = sys.stdin.read()
with log.open("a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": args, "stdin": stdin}) + "\n")
wallet, command = pathlib.Path(args[2]), args[3]


def fail(text):
    print("Error: " + text, file=sys.stderr)
    sys.exit(1)


if command == "init-fvk":
    key = stdin.strip()
    if "--fvk" in args or not key:
        fail("Incorrect HRP encoding: parse failed")
    if (flags / "slow").exists():
        time.sleep(0.4)
    if (flags / "echo-key").exists():
        fail("cannot import " + key)
    if (wallet / "keys.toml").exists():  # как create_new(true) в devtool
        fail("File exists (os error 17)")
    wallet.mkdir(parents=True)
    (wallet / "keys.toml").write_text("network = 'test'\n")
    (wallet / "data.sqlite").write_text("accounts.ufvk lives here\n")
elif not wallet.exists():
    fail("No such file or directory (os error 2)")
elif command == "sync":
    if (flags / "hang").exists():
        time.sleep(30)
    if (flags / "fail-sync").exists():
        fail("transport error")
elif command == "generate-address":
    print("utest1" + "a" * 60)
'''


# --- подмены -----------------------------------------------------------------------------

class FakeMessage:
    """Сообщение Telegram в том объёме, который нужен обработчикам. delete_errors — что бросит delete()."""

    def __init__(self, uid=USER, chat_type="private", text=None, delete_errors=()):
        self.from_user = SimpleNamespace(id=uid, language_code="ru")
        self.chat = SimpleNamespace(id=uid if chat_type == "private" else -100500, type=chat_type)
        self.text, self.caption = text, None
        self.answers: list[str] = []
        self.delete_errors = list(delete_errors)
        self.delete_calls = 0
        self.deleted = False

    async def answer(self, text, **kwargs):
        self.answers.append(text)

    async def delete(self):
        self.delete_calls += 1
        if self.delete_errors:
            raise self.delete_errors.pop(0)
        self.deleted = True
        return True


def bad_request():
    return TelegramBadRequest(method=DeleteMessage(chat_id=USER, message_id=1),
                              message="Bad Request: message can't be deleted for everyone")


class FakeRates:
    async def kzt_per_zec(self):
        return RATE

    async def quote_at(self, when, now):
        raise AssertionError("not needed here")


@pytest.fixture
def env(tmp_path):
    """Приложение с настоящей обёрткой Devtool поверх скрипта-подмены."""
    script = tmp_path / "fake_devtool.py"
    script.write_text(FAKE_DEVTOOL, encoding="utf-8")
    log = tmp_path / "devtool.log"
    wallets = tmp_path / "wallets"
    devtool = Devtool([sys.executable, str(script), str(log)], wallets)
    cfg = Config(bot_token="x", network="test", lightwalletd="zecrocks", devtool_cmd=[], wallets_dir=wallets,
                 db_path=tmp_path / "bot.sqlite", poll_seconds=20, web_base_url="https://pay.example",
                 web_app_dir=ROOT / "web" / "app", web_pkg_dir=ROOT / "web" / "core" / "pkg")
    app = App(cfg, DB(":memory:"), devtool, FakeRates())

    def calls(command=None):
        if not log.exists():
            return []
        rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        return [r for r in rows if command is None or r["argv"][3] == command]

    def flag(name):
        (tmp_path / name).write_text("")

    return SimpleNamespace(app=app, db=app.db, devtool=devtool, wallets=wallets, calls=calls, flag=flag)


def make_wallet(env, uid=USER) -> Path:
    """Подключённый кошелёк: каталог на диске и запись в базе."""
    path = env.wallets / f"u{uid}"
    path.mkdir(parents=True)
    (path / "keys.toml").write_text("network = 'test'\n")
    (path / "data.sqlite").write_text("accounts.ufvk lives here\n")
    env.db.set_wallet(uid, f"u{uid}")
    return path


def add_invoice(db, uid, number, address, expires_in=timedelta(hours=24), status=None) -> int:
    now = now_utc()
    invoice_id = db.add_invoice(uid, number, "Логотип", 300, RATE, 100_000, address, now - timedelta(hours=1),
                                now + expires_in)
    if status:
        db.update_invoice(invoice_id, status, 100_000, False)
    return invoice_id


def count(db, table, uid) -> int:
    """Число строк пользователя. Не через db.user(): он создал бы запись заново."""
    return db.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE tg_id = ?", (uid,)).fetchone()[0]


# --- B1: ключ идёт в stdin, а не в аргументы ---------------------------------------------------

async def test_key_arrives_on_stdin_and_is_absent_from_argv(env):
    await env.devtool.init_view_only("u1", KEY, name="tg1", birthday=4765000)
    await env.devtool.sync("u1")
    [init] = env.calls("init-fvk")
    assert init["stdin"] == KEY + "\n"
    assert "--fvk" not in init["argv"] and not any(KEY in a for a in init["argv"])
    assert init["argv"][:2] == ["wallet", "-w"] and init["argv"][3:] == [
        "init-fvk", "--name", "tg1", "-s", "zecrocks", "--birthday", "4765000"]
    assert (env.wallets / "u1" / "keys.toml").exists()
    # остальным командам stdin закрыт, ключа нет ни в одном вызове
    others = [c for c in env.calls() if c["argv"][3] != "init-fvk"]
    assert [c["argv"][3] for c in others] == ["sync", "enhance"] and all(c["stdin"] == "" for c in others)
    assert all(KEY not in " ".join(c["argv"]) for c in env.calls())


async def test_devtool_error_text_never_contains_the_key(env):
    env.flag("echo-key")
    with pytest.raises(DevtoolError) as err:
        await env.devtool.init_view_only("u1", KEY, name="tg1")
    assert KEY not in str(err.value) and "<key>" in str(err.value)


async def test_timeout_kills_the_process_and_waits_for_it(env):
    await env.devtool.init_view_only("u1", KEY, name="tg1")
    env.flag("hang")
    env.devtool.timeout = 0.5
    started = time.monotonic()
    with pytest.raises(DevtoolError, match="timed out"):
        await env.devtool.sync("u1")
    assert time.monotonic() - started < 10  # не ждём 30 секунд зависшей команды


def test_dead_devtool_methods_are_gone():
    assert not hasattr(Devtool, "chain_tip") and not hasattr(Devtool, "account_id")


async def test_delete_wallet_removes_directory_and_keeps_the_lock(env, monkeypatch):
    path = make_wallet(env)
    lock = env.devtool._locks["u42"]
    await env.devtool.delete_wallet("u42")
    assert not path.exists() and env.devtool._locks["u42"] is lock
    await env.devtool.delete_wallet("u42")  # удалять нечего: не ошибка

    path = make_wallet(env)

    def refuse(p):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(devtoolmod.shutil, "rmtree", refuse)
    with pytest.raises(DevtoolError):
        await env.devtool.delete_wallet("u42")
    assert path.exists()


# --- B3: сообщение с ключом ----------------------------------------------------------------

async def test_try_delete_retries_once_on_temporary_errors(monkeypatch):
    monkeypatch.setattr(botmod, "DELETE_RETRY_MAX_WAIT", 0)
    method = DeleteMessage(chat_id=USER, message_id=1)
    retry = TelegramRetryAfter(method=method, message="Too Many Requests", retry_after=0)
    net = TelegramNetworkError(method=method, message="timeout")

    m = FakeMessage(delete_errors=[retry])
    assert await try_delete(m) is True and m.delete_calls == 2 and m.deleted
    m = FakeMessage(delete_errors=[net])
    assert await try_delete(m) is True and m.delete_calls == 2
    m = FakeMessage(delete_errors=[net, net])
    assert await try_delete(m) is False and m.delete_calls == 2 and not m.deleted
    m = FakeMessage(delete_errors=[bad_request()])  # окончательный отказ: не повторяем
    assert await try_delete(m) is False and m.delete_calls == 1
    long_wait = TelegramRetryAfter(method=method, message="Too Many Requests", retry_after=3600)
    m = FakeMessage(delete_errors=[long_wait])
    assert await try_delete(m) is False and m.delete_calls == 1


async def test_connect_deletes_the_message_and_says_so(env):
    m = FakeMessage(text=f"/connect {KEY}")
    await env.app.connect(m, KEY)
    assert m.deleted and m.delete_calls == 1
    assert m.answers[0] == t("key_deleted", "ru") + "\n\n" + t("connect_wait", "ru")
    assert m.answers[-1] == t("connect_ok", "ru")
    assert env.db.user(USER)["wallet"] == "u42" and env.devtool.wallet_exists("u42")
    assert [u["tg_id"] for u in env.db.connected_users()] == [USER]
    assert KEY not in " ".join(m.answers)


async def test_failed_delete_gives_a_warning_and_no_claim_of_deletion(env):
    m = FakeMessage(text=f"/connect {KEY}", delete_errors=[bad_request()])
    await env.app.connect(m, KEY)
    assert not m.deleted
    assert m.answers[0].startswith(t("key_not_deleted", "ru"))
    everything = "\n".join(m.answers)
    assert t("key_deleted", "ru") not in everything and "удалено" not in everything
    assert "Удалите его сами" in m.answers[0] and "видел Telegram" in m.answers[0]
    assert m.answers[-1] == t("connect_ok", "ru")  # подключение при этом состоялось


def test_no_text_claims_deletion_except_the_one_sent_after_a_real_delete():
    for lang in LANGS:
        assert t("key_deleted", lang) not in t("connect_wait", lang)
        assert t("key_deleted", lang) != t("key_not_deleted", lang)
    assert "удален" not in t("connect_wait", "ru") and "deleted" not in t("connect_wait", "en")
    assert "өшірілді" not in t("connect_wait", "kk")


async def test_message_with_arguments_is_deleted_in_every_branch(env):
    # уже подключён, обычный режим
    make_wallet(env)
    m = FakeMessage()
    await env.app.connect(m, KEY)
    assert m.deleted and m.answers == [t("key_deleted", "ru") + "\n\n" + t("connect_already", "ru")]

    # ключ на сервере есть, пользователь в приватном режиме: возврат к обычному
    env.db.set_mode(USER, "private")
    m = FakeMessage()
    await env.app.connect(m, KEY)
    assert m.deleted and m.answers == [t("key_deleted", "ru") + "\n\n" + t("hosted_on", "ru")]
    assert env.calls("init-fvk") == []  # новый кошелёк ни в одной из этих веток не создавался

    # не ключ testnet
    m = FakeMessage(uid=OTHER)
    await env.app.connect(m, "uview1" + "x" * 80)
    assert m.deleted and m.answers == [t("key_deleted", "ru") + "\n\n" + t("connect_bad_key", "ru")]

    # seed-фраза и ключ для траты: отдельное предупреждение
    for secret in (SEED, SPEND):
        m = FakeMessage(uid=OTHER, delete_errors=[bad_request()])
        await env.app.connect(m, secret)
        assert m.answers == [t("key_not_deleted", "ru") + "\n\n" + t("secret_spend", "ru")]
    assert env.db.wallet_of(OTHER) is None and not env.devtool.wallet_exists(f"u{OTHER}")

    # без аргументов удалять нечего
    m = FakeMessage(uid=OTHER)
    await env.app.connect(m, "")
    assert m.delete_calls == 0 and m.answers == [t("connect_usage", "ru")]


async def test_connect_is_refused_outside_private_chats(env):
    m = FakeMessage(chat_type="supergroup", delete_errors=[bad_request()])
    await env.app.refuse_connect(m, KEY)
    assert m.delete_calls == 1
    assert m.answers == [t("key_not_deleted", "ru") + "\n\n" + t("connect_private_only", "ru")]
    assert env.calls() == [] and env.db.wallet_of(USER) is None


def test_secret_kind():
    assert secret_kind(KEY) == "view"
    assert secret_kind("uview1" + "q" * 80) == "view"  # ключ основной сети
    assert secret_kind(f"вот мой ключ: {KEY} спасибо") == "view"
    assert secret_kind(SPEND) == "spend" and secret_kind(f"ключ {SPEND}") == "spend"
    assert secret_kind(SEED) == "spend"
    assert secret_kind(" ".join([SEED, SEED])) == "spend"  # 24 слова
    assert secret_kind("\n".join(f"{i}. {w}" for i, w in enumerate(SEED.split(), 1))) == "spend"
    assert secret_kind(f"/connect {SEED}") == "spend"
    assert secret_kind(" ".join(SEED.split()[:11])) is None
    assert secret_kind("Please send the invoice for the logo and the site today, thanks.") is None
    assert secret_kind("Добрый день, пришлите счёт на пятнадцать тысяч тенге за логотип для кафе") is None
    assert secret_kind("/invoice 15000 Логотип для кафе") is None
    assert secret_kind("uviewtest1short") is None and secret_kind("") is None and secret_kind(None) is None


async def test_plain_message_with_a_secret_is_deleted_and_explained(env):
    m = FakeMessage(text=KEY)
    await env.app.secret_in_chat(m)
    assert m.deleted and m.answers == [t("key_deleted", "ru") + "\n\n" + t("secret_view", "ru")]
    assert "/private" in m.answers[0] and "/connect" in m.answers[0]
    assert m.answers[0].index("/private") < m.answers[0].index("/connect")

    m = FakeMessage(text=SEED, delete_errors=[bad_request()])
    await env.app.secret_in_chat(m)
    assert m.answers == [t("key_not_deleted", "ru") + "\n\n" + t("secret_spend", "ru")]
    assert "новый кошелёк" in m.answers[0]
    assert env.calls() == [] and env.db.wallet_of(USER) is None  # ключ из сообщения никуда не пошёл


# --- маршрутизация aiogram: какие сообщения до каких обработчиков доходят -----------------------------

class RecordingSession(BaseSession):
    """Вместо сети: записывает вызовы Bot API."""

    def __init__(self):
        super().__init__()
        self.calls = []

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, DeleteMessage):
            return True
        if isinstance(method, SendMessage):
            return Message(message_id=1000 + len(self.calls), date=datetime.now(timezone.utc),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text)
        raise AssertionError(f"unexpected call {method!r}")

    async def stream_content(self, url, headers=None, timeout=30, chunk_size=65536, raise_for_status=True):
        yield b""


def update(text, chat_type="private", edited=False, message_id=10) -> Update:
    chat = Chat(id=USER if chat_type == "private" else -100500, type=chat_type)
    message = Message(message_id=message_id, date=datetime.now(timezone.utc), chat=chat, text=text,
                      from_user=User(id=USER, is_bot=False, first_name="A", language_code="ru"))
    return Update(update_id=message_id, **{"edited_message" if edited else "message": message})


async def test_dispatcher_routes_secrets_and_group_connect(env):
    session = RecordingSession()
    bot = Bot("123456:" + "A" * 35, session=session)

    async def feed(*args, **kwargs):
        session.calls.clear()
        result = await env.app.dp.feed_update(bot, update(*args, **kwargs))
        deleted = [c.message_id for c in session.calls if isinstance(c, DeleteMessage)]
        return result, deleted, [c.text for c in session.calls if isinstance(c, SendMessage)]

    # /connect с ключом в группе: отказ, сообщение пробуем удалить, кошелёк не создаётся
    _, deleted, sent = await feed(f"/connect {KEY}", chat_type="supergroup")
    assert deleted == [10] and sent == [t("key_deleted", "ru") + "\n\n" + t("connect_private_only", "ru")]
    assert env.calls() == []

    # ключ обычным сообщением в личном чате
    _, deleted, sent = await feed(f"мой ключ {KEY}", message_id=11)
    assert deleted == [11] and sent == [t("key_deleted", "ru") + "\n\n" + t("secret_view", "ru")]

    # seed-фраза появилась после правки сообщения
    _, deleted, sent = await feed(SEED, edited=True, message_id=12)
    assert deleted == [12] and sent == [t("key_deleted", "ru") + "\n\n" + t("secret_spend", "ru")]

    # обычный текст никто не перехватывает; правка обычного текста тоже
    result, deleted, sent = await feed("привет", message_id=13)
    assert result is UNHANDLED and deleted == [] and sent == []
    result, deleted, sent = await feed("привет ещё раз", edited=True, message_id=14)
    assert result is UNHANDLED and deleted == [] and sent == []

    # команды работают как раньше, /disconnect зарегистрирован
    _, deleted, sent = await feed("/help", message_id=15)
    assert deleted == [] and sent == [t("help", "ru")]
    _, deleted, sent = await feed("/disconnect", message_id=16)
    assert deleted == [] and sent == [t("disconnect_nothing", "ru")]
    _, deleted, sent = await feed("/connect", message_id=17)
    assert deleted == [] and sent == [t("connect_usage", "ru")]
    await bot.session.close()


# --- B2: /connect дважды, /disconnect ---------------------------------------------------------------

async def test_two_concurrent_connects_leave_exactly_one_wallet(env):
    env.flag("slow")  # init-fvk идёт 0.4 с: второй /connect приходит, пока работает первый
    first, second = FakeMessage(), FakeMessage()
    await asyncio.gather(env.app.connect(first, KEY), env.app.connect(second, KEY))

    assert first.answers[-1] == t("connect_ok", "ru")
    assert second.answers == [t("key_deleted", "ru") + "\n\n" + t("connect_busy", "ru")]
    assert first.deleted and second.deleted  # оба сообщения с ключом убраны из чата
    assert len(env.calls("init-fvk")) == 1
    assert [p.name for p in env.wallets.iterdir()] == ["u42"]
    assert (env.wallets / "u42" / "keys.toml").exists() and (env.wallets / "u42" / "data.sqlite").exists()
    assert env.db.user(USER)["wallet"] == "u42"
    assert env.app._connecting == set()
    await env.devtool.sync("u42")  # кошелёк рабочий: наблюдатель может его синхронизировать

    third = FakeMessage()  # повтор после завершения: кошелёк на месте, новый не создаётся
    await env.app.connect(third, KEY)
    assert third.answers == [t("key_deleted", "ru") + "\n\n" + t("connect_already", "ru")]
    assert len(env.calls("init-fvk")) == 1 and env.devtool.wallet_exists("u42")


async def test_failed_connect_leaves_no_wallet_and_a_retry_works(env):
    env.flag("fail-sync")
    m = FakeMessage()
    await env.app.connect(m, KEY)
    assert m.answers[-1] == t("connect_fail", "ru", err="Error: transport error")
    assert not env.devtool.wallet_exists("u42") and env.db.wallet_of(USER) is None

    # след оборванной попытки (каталог есть, в базе кошелька нет) не мешает подключиться заново
    (env.wallets / "u42").mkdir(parents=True)
    (env.wallets / "u42" / "keys.toml").write_text("stale")
    (env.wallets.parent / "fail-sync").unlink()
    m = FakeMessage()
    await env.app.connect(m, KEY)
    assert m.answers[-1] == t("connect_ok", "ru") and env.db.wallet_of(USER) == "u42"
    assert (env.wallets / "u42" / "keys.toml").read_text() != "stale"


async def test_failed_connect_says_when_leftovers_could_not_be_removed(env, monkeypatch):
    env.flag("fail-sync")

    def refuse(p):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(devtoolmod.shutil, "rmtree", refuse)
    m = FakeMessage()
    await env.app.connect(m, KEY)
    assert m.answers[-1] == t("connect_fail", "ru", err="Error: transport error") + t("connect_leftover", "ru")
    assert env.db.wallet_of(USER) is None


async def test_disconnect_in_hosted_mode_removes_key_and_closes_open_invoices(env):
    path = make_wallet(env)
    open_id = add_invoice(env.db, USER, "INV-0001", "utest1open")
    old_id = add_invoice(env.db, USER, "INV-0002", "utest1old", expires_in=timedelta(minutes=-30))
    paid_id = add_invoice(env.db, USER, "INV-0003", "utest1paid", status="paid")
    env.db.upsert_payment("ab" * 32, 0, USER, paid_id, 100_000, "INV-0003", "utest1paid", 4765575, RATE,
                          "2026-12-20 10:00:00", "block")
    old_expiry, paid_expiry = env.db.invoice(old_id)["expires_at"], env.db.invoice(paid_id)["expires_at"]

    m = FakeMessage()
    await env.app.disconnect(m, "")

    assert not path.exists()
    user = env.db.user(USER)
    assert user["wallet"] is None and user["connected_at"] is None and env.db.connected_users() == []
    now = iso(now_utc())
    assert env.db.invoice(open_id)["status"] == "open" and env.db.invoice(open_id)["expires_at"] <= now
    assert env.db.invoice(old_id)["expires_at"] == old_expiry  # уже был просрочен: не трогаем
    assert env.db.invoice(paid_id)["expires_at"] == paid_expiry and env.db.invoice(paid_id)["status"] == "paid"
    assert count(env.db, "payments", USER) == 1 and count(env.db, "invoices", USER) == 3  # записи остались
    assert len(env.db.income(USER, "2026-12-01 00:00:00", "2027-01-01 00:00:00")) == 1
    [text] = m.answers
    assert text == (t("disconnect_ok", "ru") + t("disconnect_closed", "ru", count=1) + t("disconnect_next", "ru")
                    + t("disconnect_left", "ru"))
    assert "Telegram" in text and "резервные копии" in text and "/disconnect all" in text

    m = FakeMessage()  # повторно: удалять уже нечего
    await env.app.disconnect(m, "")
    assert m.answers == [t("disconnect_nothing", "ru")]


async def test_disconnect_in_private_mode_keeps_page_token_and_pool(env):
    path = make_wallet(env)
    env.app.issue_page_token(USER)
    env.db.set_mode(USER, "private")
    env.db.pool_add(USER, [("utest1free1", "1"), ("utest1free2", "2"), ("utest1used", "3")])
    invoice_id = add_invoice(env.db, USER, "INV-0001", "utest1used")
    env.db.pool_assign("utest1used", invoice_id)
    before = dict(env.db.user(USER))
    expiry = env.db.invoice(invoice_id)["expires_at"]

    m = FakeMessage()
    await env.app.disconnect(m, "")

    assert not path.exists()
    after = dict(env.db.user(USER))
    assert after["wallet"] is None and after["connected_at"] is None
    assert after["page_token_hash"] == before["page_token_hash"] is not None
    assert env.db.user_by_token_hash(before["page_token_hash"])["tg_id"] == USER
    assert after["mode"] == "private" and env.db.pool_free(USER) == 2 and env.db.pool_has(USER, "utest1used")
    assert env.db.invoice(invoice_id)["expires_at"] == expiry  # за счётом следит страница: он остаётся открытым
    assert m.answers == [t("disconnect_ok", "ru") + t("disconnect_private_note", "ru") + t("disconnect_left", "ru")]

    # пользователь приватного режима без ключа на сервере: удалять нечего, страница не затронута
    token = env.app.issue_page_token(OTHER)
    env.db.set_mode(OTHER, "private")
    m = FakeMessage(uid=OTHER)
    await env.app.disconnect(m, "")
    assert m.answers == [t("disconnect_nothing", "ru")]
    assert env.db.user_by_token_hash(token_hash(token))["tg_id"] == OTHER


async def test_disconnect_all_removes_everything_about_the_user(env):
    path = make_wallet(env)
    other_path = make_wallet(env, OTHER)
    env.app.issue_page_token(USER)
    env.db.pool_add(USER, [("utest1free1", "1"), ("utest1used", "2")])
    for uid, prefix in ((USER, "mine"), (OTHER, "other")):
        invoice_id = add_invoice(env.db, uid, "INV-0001", f"utest1{prefix}", status="paid")
        env.db.upsert_payment("cd" * 32, 0, uid, invoice_id, 100_000, "INV-0001", f"utest1{prefix}", 4765575, RATE)
    add_invoice(env.db, USER, "INV-0002", "utest1used")
    theirs = env.db.invoice_by_address(OTHER, "utest1other")["id"]
    env.db.set_client_chat(theirs, USER)  # USER открывал чужой счёт как заказчик
    env.app._net_down.add(USER)
    env.app._fail_count[USER] = 3

    m = FakeMessage()
    await env.app.disconnect(m, " ALL ")

    assert not path.exists()
    assert [count(env.db, table, USER) for table in ("users", "invoices", "payments", "address_pool")] == [0, 0, 0, 0]
    assert env.db.wallet_of(USER) is None and env.db.connected_users()[0]["tg_id"] == OTHER
    assert env.app._net_down == set() and env.app._fail_count == {}
    # чужие данные на месте, но чат USER из чужого счёта убран
    assert other_path.exists() and env.db.wallet_of(OTHER) == f"u{OTHER}"
    assert [count(env.db, table, OTHER) for table in ("users", "invoices", "payments")] == [1, 1, 1]
    assert env.db.invoice(theirs)["client_chat"] is None
    [text] = m.answers
    assert text == t("disconnect_all_ok", "ru", wallet=t("disconnect_all_wallet", "ru"), invoices=2, payments=1,
                     addresses=2)
    assert "счета: 2, платежи: 1, адреса для счетов: 2" in text
    assert "Telegram" in text and "резервные копии" in text and "в вашем браузере" in text

    # новый счёт после полного удаления снова получает первый номер
    assert env.db.next_number(USER) == "INV-0001"


async def test_database_is_cleared_only_after_the_wallet_directory_is_gone(env, monkeypatch):
    path = make_wallet(env)
    env.app.issue_page_token(USER)
    invoice_id = add_invoice(env.db, USER, "INV-0001", "utest1open")
    expiry = env.db.invoice(invoice_id)["expires_at"]
    before = dict(env.db.user(USER))

    def refuse(p):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(devtoolmod.shutil, "rmtree", refuse)
    for args in ("", "all"):
        m = FakeMessage()
        await env.app.disconnect(m, args)
        assert m.answers == [t("disconnect_fail", "ru")]
        assert "удалён" not in m.answers[0] and "Удалено" not in m.answers[0]
        assert path.exists() and dict(env.db.user(USER)) == before
        assert env.db.invoice(invoice_id)["expires_at"] == expiry and count(env.db, "invoices", USER) == 1
    assert [u["tg_id"] for u in env.db.connected_users()] == [USER]


async def test_disconnect_usage_and_disconnect_during_connect(env):
    m = FakeMessage()
    await env.app.disconnect(m, "everything")
    assert m.answers == [t("disconnect_usage", "ru")]

    env.flag("slow")
    connecting, leaving = FakeMessage(), FakeMessage()
    await asyncio.gather(env.app.connect(connecting, KEY), env.app.disconnect(leaving, ""))
    # /disconnect дождался конца подключения и удалил только что созданный кошелёк
    assert connecting.answers[-1] == t("connect_ok", "ru")
    assert leaving.answers[0] == t("disconnect_queued", "ru") and leaving.answers[1].startswith(t("disconnect_ok", "ru"))
    assert not env.devtool.wallet_exists("u42") and env.db.wallet_of(USER) is None


async def test_watcher_stops_when_wallet_was_disconnected_during_sync(env, monkeypatch):
    class DisconnectingDevtool:
        """sync, во время которого пользователь успел отправить /disconnect."""

        def __init__(self, db, fail=False):
            self.db, self.fail = db, fail

        async def sync(self, wallet):
            self.db.clear_wallet(USER)
            if self.fail:
                raise DevtoolError("No such file or directory (os error 2)")

        async def transactions(self, wallet):
            return []

    processed = []
    monkeypatch.setattr(botmod, "process", lambda *a, **kw: processed.append(a) or [])
    bot = SimpleNamespace(sent=[])

    for fail in (False, True):
        env.db.set_wallet(USER, "u42")
        [user] = env.db.connected_users()
        env.app.devtool = DisconnectingDevtool(env.db, fail)
        await env.app.check_user(bot, user)
        assert processed == [] and env.app._fail_count == {} and env.app._net_down == set()

    # обычный проход без отключения по-прежнему доходит до process
    env.db.set_wallet(USER, "u42")
    [user] = env.db.connected_users()
    env.app.devtool = SimpleNamespace(sync=DisconnectingDevtool(env.db).transactions,
                                      transactions=DisconnectingDevtool(env.db).transactions)
    monkeypatch.setattr(botmod, "quotes_for", lambda *a, **kw: asyncio.sleep(0, {}))
    await env.app.check_user(bot, user)
    assert len(processed) == 1


# --- /start и /help -----------------------------------------------------------------------------

def test_start_and_help_put_private_mode_first_and_mention_disconnect():
    for lang in LANGS:
        for key in ("start", "help", "need_connect"):
            text = t(key, lang)
            assert text.index("/private") < text.index("/connect"), (key, lang)
        assert "/disconnect" in t("help", lang) and "/disconnect all" in t("help", lang)
        assert "/disconnect" in t("start", lang) and "/disconnect" in t("connect_ok", lang)
        assert "/disconnect" in t("private_hosted_note", lang)
    assert "на сервере оператора" in t("help", "ru") and "на сервере оператора" in t("start", "ru")
    assert "operator's server" in t("help", "en") and "operator's server" in t("start", "en")
    assert "серверінде сақталады" in t("help", "kk") and "серверінде сақталады" in t("start", "kk")
