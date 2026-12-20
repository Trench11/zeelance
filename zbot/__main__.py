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
from .zcash.devtool import Devtool

log = logging.getLogger("zbot")

COMMANDS = {  # команда: (ru, kk, en)
    "invoice": ("Новый счёт", "Жаңа шот", "New invoice"),
    "invoices": ("Мои счета", "Менің шоттарым", "My invoices"),
    "report": ("Доходы за месяц", "Айлық табыс", "Monthly income"),
    "tax": ("Черновик декларации", "Декларация жобасы", "Tax return draft"),
    "connect": ("Подключить кошелёк", "Әмиянды қосу", "Connect wallet"),
    "accountant": ("Для бухгалтера", "Бухгалтерге", "For your accountant"),
    "privacy": ("Кто что видит", "Кім нені көреді", "Who sees what"),
    "lang": ("Язык", "Тіл", "Language"),
    "help": ("Помощь", "Көмек", "Help"),
}


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    app = App(cfg, DB(cfg.db_path), Devtool(cfg.devtool_cmd, cfg.wallets_dir, cfg.lightwalletd), RateSource())
    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode="HTML"))
    for i, code in enumerate(("ru", "kk", None)):
        await bot.set_my_commands([BotCommand(command=c, description=d[i if code else 2]) for c, d in COMMANDS.items()],
                                  language_code=code)
    log.info("bot started, network=%s, server=%s", cfg.network, cfg.lightwalletd)
    watcher = asyncio.create_task(app.watch_forever(bot))
    try:
        await app.dp.start_polling(bot)
    finally:
        watcher.cancel()


if __name__ == "__main__":
    asyncio.run(main())
