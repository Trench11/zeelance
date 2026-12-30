"""Точка входа: python -m zbot"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand

from .bot import App
from .config import load_config
from .db import DB
from .rates import RateSource
from .web import start_web
from .zcash.devtool import Devtool
from .zcash.lwd import Lightwalletd, endpoint

log = logging.getLogger("zbot")

COMMANDS = {  # команда: (ru, kk, en)
    "invoice": ("Новый счёт", "Жаңа шот", "New invoice"),
    "invoices": ("Мои счета", "Менің шоттарым", "My invoices"),
    "report": ("Доходы за месяц", "Айлық табыс", "Monthly income"),
    "tax": ("Черновик декларации", "Декларация жобасы", "Tax return draft"),
    "private": ("Приватный режим: ключ у вас", "Жеке режим: кілт сізде", "Private mode: key stays with you"),
    "connect": ("Обычный режим: ключ на сервере", "Әдеттегі режим: кілт серверде", "Regular mode: key on the server"),
    "disconnect": ("Удалить ключ с сервера", "Кілтті серверден өшіру", "Remove the key from the server"),
    "accountant": ("Для бухгалтера", "Бухгалтерге", "For your accountant"),
    "privacy": ("Кто что видит", "Кім нені көреді", "Who sees what"),
    "lang": ("Язык", "Тіл", "Language"),
    "help": ("Помощь", "Көмек", "Help"),
}


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    # Один клиент lightwalletd на весь бот: высота сети для подтверждений, сверка платежей с блоками
    # и ретранслятор блоков для страницы. Соединение открывается при первом запросе.
    try:
        lwd = Lightwalletd(endpoint(cfg.lightwalletd, cfg.network))
    except ValueError as e:  # без узла платежи не подтвердить: лучше не стартовать с опечаткой в настройке
        raise SystemExit(str(e)) from e
    app = App(cfg, DB(cfg.db_path), Devtool(cfg.devtool_cmd, cfg.wallets_dir, cfg.lightwalletd), RateSource(), lwd)
    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode="HTML"))
    for i, code in enumerate(("ru", "kk", None)):
        await bot.set_my_commands([BotCommand(command=c, description=d[i if code else 2]) for c, d in COMMANDS.items()],
                                  language_code=code)
    log.info("bot started, network=%s, server=%s, confirmations=%s", cfg.network, cfg.lightwalletd, cfg.min_confirmations)
    watcher = asyncio.create_task(app.watch_forever(bot))
    try:  # страница приватного режима; без неё бот продолжает работать в обычном режиме
        web = await start_web(app, bot, lwd)
    except Exception:  # noqa: BLE001 — например, занят порт
        log.exception("web server did not start, private mode is unavailable")
        web = None
    try:
        await app.dp.start_polling(bot)
    finally:
        watcher.cancel()
        if web is not None:
            await web.cleanup()
        await lwd.close()


if __name__ == "__main__":
    asyncio.run(main())
