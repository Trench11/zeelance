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

COMMANDS = [
    ("invoice", "Новый счёт / New invoice"),
    ("invoices", "Мои счета / My invoices"),
    ("report", "Доходы за месяц / Monthly income"),
    ("connect", "Подключить кошелёк / Connect wallet"),
    ("accountant", "Для бухгалтера / For accountant"),
    ("privacy", "Кто что видит / Who sees what"),
    ("lang", "Язык / Language"),
    ("help", "Помощь / Help"),
]


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    app = App(cfg, DB(cfg.db_path), Devtool(cfg.devtool_cmd, cfg.wallets_dir, cfg.lightwalletd), RateSource())
    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode="HTML"))
    await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in COMMANDS])
    log.info("bot started, network=%s, server=%s", cfg.network, cfg.lightwalletd)
    watcher = asyncio.create_task(app.watch_forever(bot))
    try:
        await app.dp.start_polling(bot)
    finally:
        watcher.cancel()


if __name__ == "__main__":
    asyncio.run(main())
