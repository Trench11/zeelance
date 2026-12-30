"""Курс ZEC в тенге (CoinGecko). Цена в ₸ — это пересчёт по курсу, а не расчёт в тенге."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx

COINGECKO_URL = "https://api.coingecko.com/api/v3/simple/price?ids=zcash&vs_currencies=kzt"
COINGECKO_RANGE_URL = "https://api.coingecko.com/api/v3/coins/zcash/market_chart/range"
FRESH_BLOCK = timedelta(hours=1)  # для блока моложе часа текущий курс и есть курс на время блока
HISTORY_WINDOW = timedelta(days=1)  # окно вокруг времени блока: в старой истории точки раз в сутки


class RateError(RuntimeError):
    pass


@dataclass(frozen=True)
class Quote:
    rate: float
    source: str  # block — курс на время блока; detection — на момент обнаружения (история недоступна)


class RateSource:
    """Кэширует курс на ttl секунд. FIXED_RATE_KZT в .env — запасной курс без сети."""

    def __init__(self, ttl: float = 300, client: httpx.AsyncClient | None = None):
        self.ttl = ttl
        self._client = client
        self._cached: tuple[float, float] | None = None  # (rate, timestamp)
        self._history: dict[int, float] = {}  # час (unix // 3600) -> курс
        fixed = os.environ.get("FIXED_RATE_KZT")
        self.fixed = float(fixed) if fixed else None

    async def _get_json(self, url: str, params: dict | None = None):
        client = self._client or httpx.AsyncClient(timeout=10)
        try:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            return resp.json()
        finally:
            if self._client is None:
                await client.aclose()

    async def kzt_per_zec(self) -> float:
        if self.fixed:
            return self.fixed
        if self._cached and time.monotonic() - self._cached[1] < self.ttl:
            return self._cached[0]
        try:
            rate = float((await self._get_json(COINGECKO_URL))["zcash"]["kzt"])
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            if self._cached:  # лучше слегка устаревший курс, чем никакого
                return self._cached[0]
            raise RateError(f"rate unavailable: {exc}") from exc
        if rate <= 0:
            raise RateError("rate must be positive")
        self._cached = (rate, time.monotonic())
        return rate

    async def kzt_per_zec_at(self, when: datetime) -> float:
        """Исторический курс: ближайшая ко времени `when` точка CoinGecko."""
        hour = int(when.timestamp()) // 3600
        if hour in self._history:
            return self._history[hour]
        ts = when.timestamp()
        try:
            data = await self._get_json(COINGECKO_RANGE_URL, {
                "vs_currency": "kzt",
                "from": int(ts - HISTORY_WINDOW.total_seconds()),
                "to": int(ts + HISTORY_WINDOW.total_seconds()),
            })
            ms, rate = min(data["prices"], key=lambda point: abs(point[0] / 1000 - ts))
            rate = float(rate)
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise RateError(f"historical rate unavailable: {exc}") from exc
        if rate <= 0 or abs(ms / 1000 - ts) > HISTORY_WINDOW.total_seconds():
            raise RateError("no historical rate near the block time")
        self._history[hour] = rate
        return rate

    async def quote_at(self, when: datetime, now: datetime) -> Quote:
        """Курс для платежа из блока со временем `when`.

        Свежий блок — текущий курс. Старый блок — исторический курс; если история недоступна,
        берём текущий и честно помечаем его как «курс на момент обнаружения».
        """
        current = await self.kzt_per_zec()
        if self.fixed or now - when < FRESH_BLOCK:
            return Quote(current, "block")
        try:
            return Quote(await self.kzt_per_zec_at(when), "block")
        except RateError:
            return Quote(current, "detection")
