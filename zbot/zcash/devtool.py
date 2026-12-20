"""Асинхронная обёртка над zcash-devtool.

Бот держит для каждого фрилансера отдельный **view-only** кошелёк (только ключ просмотра).
Ключей для траты у бота нет: devtool физически не может отправить деньги из такого кошелька.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .listtx import WalletTx, parse_list_tx

_ADDRESS = re.compile(r"\b(utest1[0-9a-z]+|u1[0-9a-z]+)\b")
_ACCOUNT_UUID = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")


class DevtoolError(RuntimeError):
    """devtool завершился с ошибкой (сеть, неверный ключ и т.п.)."""


@dataclass
class DevtoolResult:
    stdout: str
    stderr: str


class Devtool:
    def __init__(self, cmd: list[str], wallets_dir: Path, server: str = "zecrocks", timeout: float = 600):
        self.cmd = cmd
        self.wallets_dir = wallets_dir
        self.server = server
        self.timeout = timeout
        # devtool хранит кошелёк в SQLite: команды по одному кошельку выполняем по очереди
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def wallet_path(self, wallet: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", wallet):
            raise ValueError("bad wallet name")
        return self.wallets_dir / wallet

    async def _run(self, *args: str) -> DevtoolResult:
        proc = await asyncio.create_subprocess_exec(
            *self.cmd, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=self.timeout)
        except TimeoutError:
            proc.kill()
            raise DevtoolError(f"zcash-devtool timed out: {args[:3]}")
        stdout, stderr = out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
        if proc.returncode != 0:
            tail = (stderr or stdout).strip().splitlines()[-3:]
            raise DevtoolError(" | ".join(tail) or f"exit code {proc.returncode}")
        return DevtoolResult(stdout, stderr)

    async def _wallet(self, wallet: str, *args: str) -> str:
        async with self._locks[wallet]:
            res = await self._run("wallet", "-w", str(self.wallet_path(wallet)), *args)
        return res.stdout

    # --- команды ---------------------------------------------------------

    async def chain_tip(self) -> int:
        """Высота последнего блока (нужна для birthday нового кошелька)."""
        res = await self._run("wallet", "get-info", "-s", self.server)
        line = next(l for l in res.stdout.splitlines() if l.startswith("{"))
        return int(json.loads(line)["chain_tip_height"])

    async def init_view_only(self, wallet: str, ufvk: str, name: str, birthday: int | None = None) -> None:
        """Создать view-only кошелёк из ключа просмотра (UFVK)."""
        args = ["init-fvk", "--name", name, "--fvk", ufvk, "-s", self.server]
        if birthday is not None:
            args += ["--birthday", str(birthday)]
        self.wallet_path(wallet).parent.mkdir(parents=True, exist_ok=True)
        await self._wallet(wallet, *args)

    async def account_id(self, wallet: str) -> str:
        out = await self._wallet(wallet, "list-accounts")
        m = _ACCOUNT_UUID.search(out)
        if not m:
            raise DevtoolError("no account in wallet")
        return m.group(1)

    async def new_address(self, wallet: str) -> str:
        """Новый адрес под счёт (diversified). Только защищённый получатель."""
        out = await self._wallet(wallet, "generate-address", "-p", "orchard")
        m = _ADDRESS.search(out)
        if not m:
            raise DevtoolError("could not parse generated address")
        return m.group(1)

    async def sync(self, wallet: str) -> None:
        await self._wallet(wallet, "sync", "-s", self.server)
        # enhance дотягивает полные данные транзакций — без него нет memo
        await self._wallet(wallet, "enhance", "-s", self.server)

    async def transactions(self, wallet: str) -> list[WalletTx]:
        return parse_list_tx(await self._wallet(wallet, "list-tx"))
