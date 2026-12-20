"""Построение платёжных ссылок ZIP-321 (https://zips.z.cash/zip-0321).

Пример: zcash:utest1...?amount=0.001&memo=SU5WLTE&message=...
"""

from __future__ import annotations

import base64
from decimal import Decimal
from urllib.parse import quote

ZATOSHI_PER_ZEC = 100_000_000
MAX_MEMO_BYTES = 512


def format_zec(zatoshi: int) -> str:
    """Сумма в ZEC без лишних нулей: 100000 -> '0.001'."""
    if zatoshi <= 0:
        raise ValueError("amount must be positive")
    value = (Decimal(zatoshi) / ZATOSHI_PER_ZEC).quantize(Decimal("0.00000001"))
    text = format(value, "f").rstrip("0").rstrip(".")
    return text


def encode_memo(memo: str) -> str:
    """Memo в base64url без '=' (так требует ZIP-321)."""
    raw = memo.encode("utf-8")
    if len(raw) > MAX_MEMO_BYTES:
        raise ValueError(f"memo is longer than {MAX_MEMO_BYTES} bytes")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def payment_uri(address: str, zatoshi: int, memo: str | None = None, message: str | None = None) -> str:
    """Ссылка на оплату одному получателю.

    memo — попадает в зашифрованную записку транзакции (видит только получатель).
    message — подсказка для кошелька плательщика, в блокчейн не пишется.
    """
    if not address:
        raise ValueError("address is required")
    if memo is not None and address.startswith(("t1", "t3", "tm", "t2")):
        raise ValueError("memo is only allowed for shielded addresses")
    params = [f"amount={format_zec(zatoshi)}"]
    if memo:
        params.append(f"memo={encode_memo(memo)}")
    if message:
        params.append(f"message={quote(message, safe='')}")
    return f"zcash:{address}?" + "&".join(params)
