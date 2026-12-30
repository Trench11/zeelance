"""Дефекты, найденные независимым ревью второй волны, и проверки того, что они исправлены."""

import asyncio
from datetime import timedelta

from aiogram import Bot
from aiogram.methods import SendMessage

from test_confirmations import ALL_TIME, post_notes, state_of
from test_hosted_key import RecordingSession, env, update  # noqa: F401 — env: фикстура
from test_private_mode import (ADDRESS, DIV_INDEX, HEIGHT, OTHER_ADDRESS, RATE, USER, FakeLwd, app,  # noqa: F401
                               make_app, note, private_invoice, site)
from zbot.db import now_utc
from zbot.texts import t
from zbot.zcash.lwd import LwdError


# --- F1: оценка высоты счёта без created_height закрепляется, scan_from не ползёт вниз ---------------

async def test_estimated_height_is_stored_once_so_scan_from_does_not_drift(site):  # noqa: F811
    now = now_utc()
    invoice_id = site.db.add_invoice(USER, "INV-0001", "x", 300, RATE, 1000, "utest1old", now - timedelta(hours=6),
                                     now + timedelta(hours=18))
    assert site.db.invoice(invoice_id)["created_height"] is None

    first = (await state_of(site))["scan_from"]
    stored = site.db.invoice(invoice_id)["created_height"]
    assert stored is not None and first == stored - 1 and site.lwd.tip_height - 800 < first < site.lwd.tip_height - 288

    site.lwd.tip_height += 500  # сеть ушла вперёд: начало поиска для того же счёта остаётся прежним
    assert (await state_of(site))["scan_from"] == first
    assert site.db.invoice(invoice_id)["created_height"] == stored


async def test_height_is_not_estimated_while_the_tip_is_unknown(site):  # noqa: F811
    now = now_utc()
    invoice_id = site.db.add_invoice(USER, "INV-0001", "x", 300, RATE, 1000, "utest1old", now, now + timedelta(hours=24))

    async def down():
        raise LwdError("lightwalletd tip unavailable")

    site.lwd.tip = down
    assert (await state_of(site))["scan_from"] is None
    assert site.db.invoice(invoice_id)["created_height"] is None  # запишем, когда узел ответит


# --- F2: два счёта подряд в приватном режиме получают разные адреса ----------------------------------

async def test_two_invoices_at_once_get_different_pool_addresses(tmp_path):
    application = make_app(tmp_path)
    lwd = FakeLwd()

    async def slow_tip():
        await asyncio.sleep(0.05)  # запрос высоты занимает время: раньше второй счёт успевал взять тот же адрес
        return lwd.tip_height

    lwd.tip = slow_tip
    application.lwd = lwd
    application.db.set_mode(USER, "private")
    application.db.pool_add(USER, [(ADDRESS, DIV_INDEX), (OTHER_ADDRESS, "2")])

    first, second = await asyncio.gather(application.create_invoice(USER, 300, "a"),
                                         application.create_invoice(USER, 500, "b"))
    assert {first["address"], second["address"]} == {ADDRESS, OTHER_ADDRESS}
    assert {first["number"], second["number"]} == {"INV-0001", "INV-0002"}


# --- F3: /private и /disconnect вне личного чата ничего не раскрывают --------------------------------

async def test_private_and_disconnect_are_refused_outside_private_chats(env):  # noqa: F811
    session = RecordingSession()
    bot = Bot("123456:" + "A" * 35, session=session)

    async def feed(text, chat_type, message_id):
        session.calls.clear()
        await env.app.dp.feed_update(bot, update(text, chat_type=chat_type, message_id=message_id))
        return [c.text for c in session.calls if isinstance(c, SendMessage)]

    for i, command in enumerate(("/private", "/disconnect", "/disconnect all")):
        assert await feed(command, "supergroup", 20 + i) == [t("private_chat_only", "ru")]
    assert env.db.user(USER)["page_token_hash"] is None  # ссылку в группе никто не получил

    [link] = await feed("/private", "private", 30)
    assert "https://pay.example/#t=" in link and env.db.user(USER)["page_token_hash"] is not None
    await bot.session.close()


# --- F4: один ответ узла «транзакции в блоке нет» не отзывает платёж ---------------------------------

async def test_one_wrong_block_answer_does_not_retract_a_private_payment(site):  # noqa: F811
    inv = await private_invoice(site)
    site.app.lwd = site.lwd
    site.lwd.tip_height = HEIGHT
    await post_notes(site, note())
    real_block = site.lwd.raw[HEIGHT]

    site.lwd.raw[HEIGHT] = site.lwd.raw[HEIGHT - 1]  # отстающий узел за тем же адресом отдал другой блок
    site.lwd.tip_height = HEIGHT + 1
    await site.app.watch_once(site.bot)
    assert len(site.bot.sent) == 1 and len(site.db.payments_for_invoice(inv["id"])) == 1

    site.lwd.raw[HEIGHT] = real_block  # следующий ответ верный: счётчик промахов обнуляется
    await site.app.watch_once(site.bot)
    assert site.app._misses == {} and len(site.bot.sent) == 1

    site.lwd.raw[HEIGHT] = site.lwd.raw[HEIGHT - 1]  # ещё один одиночный промах позже — снова не повод
    await site.app.watch_once(site.bot)
    assert len(site.bot.sent) == 1 and len(site.db.payments_for_invoice(inv["id"])) == 1

    site.lwd.raw[HEIGHT] = real_block
    site.lwd.tip_height = HEIGHT + 2
    await site.app.watch_once(site.bot)
    assert "INV-0001 оплачен" in site.bot.sent[1][1] and site.db.invoice(inv["id"])["status"] == "paid"
    assert site.app._misses == {}


# --- F5: /disconnect all во время запроса страницы: платёж не записывается ---------------------------

async def test_notes_in_flight_are_not_recorded_after_the_user_erased_everything(site):  # noqa: F811
    await private_invoice(site)
    entered, release = asyncio.Event(), asyncio.Event()
    real_block = site.lwd.block

    async def held_block(height):
        entered.set()
        await release.wait()
        return await real_block(height)

    site.lwd.block = held_block
    request = asyncio.ensure_future(site.client.post("/api/notes", headers=site.auth, json={"notes": [note()]}))
    await entered.wait()
    site.db.forget_user(USER)  # то, что делает /disconnect all
    release.set()
    resp = await request

    assert resp.status == 401
    counts = {table: site.db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
              for table in ("users", "invoices", "payments", "address_pool")}
    assert counts == {"users": 0, "invoices": 0, "payments": 0, "address_pool": 0}
    assert site.bot.sent == [] and site.db.income(USER, *ALL_TIME) == []


# --- F6: /start не сбрасывает язык, выбранный через /lang -------------------------------------------

async def test_start_sets_the_language_only_for_a_new_user(env):  # noqa: F811
    session = RecordingSession()
    bot = Bot("123456:" + "A" * 35, session=session)

    async def feed(text, message_id):
        session.calls.clear()
        await env.app.dp.feed_update(bot, update(text, message_id=message_id))
        return [c.text for c in session.calls if isinstance(c, SendMessage)]

    assert await feed("/start", 40) == [t("start", "ru")]  # первое знакомство: язык из Telegram
    env.db.set_mode(USER, "private")  # приватный режим: ни кошелька, ни даты подключения
    env.db.set_lang(USER, "kk")
    assert await feed("/start", 41) == [t("start", "kk")]
    assert env.db.user(USER)["lang"] == "kk"
    await bot.session.close()
