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
    # Страница приватного режима: веб-сервер внутри процесса бота
    web_host: str = "127.0.0.1"
    web_port: int = 8080
    web_base_url: str = "http://localhost:8080"
    web_app_dir: Path = Path("web/app")
    web_pkg_dir: Path = Path("web/core/pkg")
    # Сколько подтверждений нужно платежу, чтобы счёт стал оплаченным (1 — достаточно попасть в блок)
    min_confirmations: int = 3


def _min_confirmations() -> int:
    raw = os.environ.get("MIN_CONFIRMATIONS", "").strip() or "3"
    if not raw.isdigit() or not 1 <= int(raw) <= 1000:
        raise SystemExit("MIN_CONFIRMATIONS must be a whole number from 1 to 1000.")
    return int(raw)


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
        web_host=os.environ.get("WEB_HOST", "127.0.0.1"),
        web_port=int(os.environ.get("WEB_PORT", "8080")),
        web_base_url=os.environ.get("WEB_BASE_URL", "http://localhost:8080").rstrip("/"),
        web_app_dir=Path(os.environ.get("WEB_APP_DIR", "web/app")),
        web_pkg_dir=Path(os.environ.get("WEB_PKG_DIR", "web/core/pkg")),
        min_confirmations=_min_confirmations(),
    )
