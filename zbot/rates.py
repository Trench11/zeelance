"""Курс ZEC в тенге (CoinGecko). Цена в ₸ — это пересчёт по курсу, а не расчёт в тенге."""

from __future__ import annotations

import os
import time

import httpx

COINGECKO_URL = "https://api.coingecko.com/api/v3/simple/price?ids=zcash&vs_currencies=kzt"


class RateError(RuntimeError):
    pass


class RateSource:
    """Кэширует курс на ttl секунд. FIXED_RATE_KZT в .env — запасной курс без сети."""

    def __init__(self, ttl: float = 300, client: httpx.AsyncClient | None = None):
        self.ttl = ttl
        self._client = client
        self._cached: tuple[float, float] | None = None  # (rate, timestamp)
        fixed = os.environ.get("FIXED_RATE_KZT")
        self.fixed = float(fixed) if fixed else None

    async def kzt_per_zec(self) -> float:
        if self.fixed:
            return self.fixed
        if self._cached and time.monotonic() - self._cached[1] < self.ttl:
            return self._cached[0]
        try:
            client = self._client or httpx.AsyncClient(timeout=10)
            try:
                resp = await client.get(COINGECKO_URL)
                resp.raise_for_status()
                rate = float(resp.json()["zcash"]["kzt"])
            finally:
                if self._client is None:
                    await client.aclose()
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            if self._cached:  # лучше слегка устаревший курс, чем никакого
                return self._cached[0]
            raise RateError(f"rate unavailable: {exc}") from exc
        if rate <= 0:
            raise RateError("rate must be positive")
        self._cached = (rate, time.monotonic())
        return rate
