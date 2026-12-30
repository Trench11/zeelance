"""Асинхронная обёртка над zcash-devtool.

Бот держит для каждого фрилансера отдельный **view-only** кошелёк (только ключ просмотра).
Ключей для траты у бота нет: devtool физически не может отправить деньги из такого кошелька.
"""

from __future__ import annotations

import asyncio
import re
import shutil
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .listtx import WalletTx, parse_list_tx

_ADDRESS = re.compile(r"\b(utest1[0-9a-z]+|u1[0-9a-z]+)\b")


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

    async def _run(self, *args: str, stdin_data: bytes | None = None) -> DevtoolResult:
        """Запустить devtool. stdin_data уходит процессу на stdin: так передаём то, что нельзя
        показывать в списке процессов (аргументы командной строки видны через ps и docker top)."""
        proc = await asyncio.create_subprocess_exec(
            *self.cmd, *args,
            stdin=asyncio.subprocess.PIPE if stdin_data is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(stdin_data), timeout=self.timeout)
        except TimeoutError:
            proc.kill()
            await proc.wait()  # дождаться завершения: иначе остаётся процесс-зомби
            raise DevtoolError(f"zcash-devtool timed out: {args[:3]}")
        stdout, stderr = out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
        if proc.returncode != 0:
            tail = (stderr or stdout).strip().splitlines()[-3:]
            raise DevtoolError(" | ".join(tail) or f"exit code {proc.returncode}")
        return DevtoolResult(stdout, stderr)

    async def _wallet(self, wallet: str, *args: str, stdin_data: bytes | None = None) -> str:
        async with self._locks[wallet]:
            res = await self._run("wallet", "-w", str(self.wallet_path(wallet)), *args, stdin_data=stdin_data)
        return res.stdout

    # --- команды ---------------------------------------------------------

    async def init_view_only(self, wallet: str, ufvk: str, name: str, birthday: int | None = None) -> None:
        """Создать view-only кошелёк из ключа просмотра (UFVK).

        Ключ передаётся только через stdin. Нужен devtool с патчем patches/devtool-init-fvk-stdin.patch
        (Dockerfile его применяет); запасного пути через аргумент --fvk нет намеренно.
        """
        args = ["init-fvk", "--name", name, "-s", self.server]
        if birthday is not None:
            args += ["--birthday", str(birthday)]
        self.wallet_path(wallet).parent.mkdir(parents=True, exist_ok=True)
        try:
            await self._wallet(wallet, *args, stdin_data=(ufvk + "\n").encode("utf-8"))
        except DevtoolError as e:  # текст ошибки уходит в чат и в лог: ключа в нём быть не должно
            raise DevtoolError(str(e).replace(ufvk, "<key>")) from None

    def wallet_exists(self, wallet: str) -> bool:
        return self.wallet_path(wallet).exists()

    async def delete_wallet(self, wallet: str) -> None:
        """Удалить каталог кошелька целиком: в его data.sqlite ключ просмотра лежит открытым текстом.

        Удаляем под замком кошелька, чтобы не попасть в середину sync. Замок из словаря не убираем:
        его может ждать другая задача, и следующая получила бы уже другой замок.
        """
        path = self.wallet_path(wallet)
        async with self._locks[wallet]:
            if not path.exists() and not path.is_symlink():
                return
            try:
                await asyncio.to_thread(shutil.rmtree, path)
            except OSError as e:
                raise DevtoolError(f"could not remove the wallet directory: {e.strerror or type(e).__name__}") from e
            if path.exists() or path.is_symlink():
                raise DevtoolError("the wallet directory is still there after removal")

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
