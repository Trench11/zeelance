"""Настройки из переменных окружения (.env). Секреты в код не попадают."""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    network: str
    lightwalletd: str
    devtool_cmd: list[str]
    wallets_dir: Path
    db_path: Path
    poll_seconds: int


def load_config() -> Config:
    load_dotenv()
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token or token == "put-your-bot-token-here":
        raise SystemExit("BOT_TOKEN is not set. Copy .env.example to .env and put your token from @BotFather.")
    network = os.environ.get("ZCASH_NETWORK", "test")
    if network != "test":
        raise SystemExit("Only ZCASH_NETWORK=test is supported in this prototype.")
    return Config(
        bot_token=token,
        network=network,
        lightwalletd=os.environ.get("LIGHTWALLETD", "zecrocks"),
        devtool_cmd=shlex.split(os.environ.get("DEVTOOL_CMD", "zcash-devtool")),
        wallets_dir=Path(os.environ.get("WALLETS_DIR", "data/wallets")),
        db_path=Path(os.environ.get("DB_PATH", "data/bot.sqlite")),
        poll_seconds=int(os.environ.get("POLL_SECONDS", "20")),
    )
