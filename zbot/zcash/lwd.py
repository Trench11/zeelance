"""Клиент lightwalletd для ретранслятора блоков приватного режима.

Компактные блоки — публичные данные сети. Вызовы gRPC «обобщённые»: байты как есть,
запросы собираются вручную (pbwire), поэтому protoc и сгенерированный код не нужны.
"""

from __future__ import annotations

import asyncio
import time

import grpc

from . import pbwire

SERVICE = "/cash.z.wallet.sdk.rpc.CompactTxStreamer/"
MAX_RANGE = 1000
# Алиасы серверов, как в zcash-devtool (src/remote.rs)
ALIASES = {"zecrocks": {"test": "testnet.zec.rocks:443", "main": "zec.rocks:443"}}


class LwdError(RuntimeError):
    """lightwalletd недоступен или ответил не тем, что просили."""


def endpoint(server: str, network: str) -> str:
    """'zecrocks' -> 'testnet.zec.rocks:443'; 'host:port' остаётся как есть."""
    if server in ALIASES:
        return ALIASES[server][network]
    host, _, port = server.rpartition(":")
    if not host or not port.isdigit():
        raise ValueError(f"LIGHTWALLETD must be 'zecrocks' or host:port, got {server!r}")
    return server


class Lightwalletd:
    def __init__(self, target: str, tip_ttl: float = 5.0, parallel: int = 4):
        self.target = target
        self.tip_ttl = tip_ttl
        self._channel: grpc.aio.Channel | None = None
        self._tip: tuple[int, float] | None = None  # (высота, время запроса)
        self._slots = asyncio.Semaphore(parallel)  # не даём завалить чужой сервер запросами

    def _chan(self) -> grpc.aio.Channel:
        if self._channel is None:  # канал создаём уже внутри работающего цикла событий
            self._channel = grpc.aio.secure_channel(
                self.target, grpc.ssl_channel_credentials(),
                options=[("grpc.max_receive_message_length", 64 * 1024 * 1024)],
            )
        return self._channel

    async def close(self) -> None:
        if self._channel is not None:
            await self._channel.close()
            self._channel = None

    async def tip(self) -> int:
        """Высота последнего блока (GetLatestBlock). Кэш на несколько секунд."""
        if self._tip and time.monotonic() - self._tip[1] < self.tip_ttl:
            return self._tip[0]
        try:
            async with self._slots:
                raw = await self._chan().unary_unary(SERVICE + "GetLatestBlock")(b"", timeout=20)
            height = next((v for n, v in pbwire.fields(raw) if n == 1 and isinstance(v, int)), 0)
        except (grpc.RpcError, ValueError) as e:
            raise LwdError(f"lightwalletd tip unavailable: {_code(e)}") from e
        if height <= 0:
            raise LwdError("lightwalletd returned no tip height")
        self._tip = (height, time.monotonic())
        return height

    async def blocks(self, start: int, end: int) -> list[bytes]:
        """Сырые CompactBlock высот start..end включительно (GetBlockRange, все защищённые пулы)."""
        if not 0 < start <= end or end - start >= MAX_RANGE:
            raise ValueError("bad block range")
        request = pbwire.message((1, pbwire.message((1, start))), (2, pbwire.message((1, end))))
        out: list[bytes] = []
        try:
            async with self._slots:
                async for raw in self._chan().unary_stream(SERVICE + "GetBlockRange")(request, timeout=120):
                    out.append(raw)
        except grpc.RpcError as e:
            raise LwdError(f"lightwalletd blocks unavailable: {_code(e)}") from e
        if len(out) != end - start + 1:
            raise LwdError(f"lightwalletd returned {len(out)} blocks instead of {end - start + 1}")
        return out

    async def block(self, height: int) -> pbwire.BlockInfo:
        """Один блок, разобранный до высоты, времени и списка txid."""
        [raw] = await self.blocks(height, height)
        try:
            info = pbwire.block_info(raw)
        except ValueError as e:
            raise LwdError("lightwalletd returned a malformed block") from e
        if info.height != height:
            raise LwdError(f"lightwalletd returned block {info.height} instead of {height}")
        return info


def _code(e: Exception) -> str:
    code = getattr(e, "code", None)
    return str(code()) if callable(code) else type(e).__name__
