"""Разбор текстового вывода `zcash-devtool wallet list-tx`.

CSV-режим devtool не содержит txid и адрес получателя, поэтому разбираем текст.
Формат взят из src/commands/wallet/list_tx.rs (коммит 8e760fe):

    <txid>
         Mined: <height> (<block time>)        | либо:   Unmined (expiry height: N)
        Amount:   0.00100000 TAZ
      Fee paid:   0.00002000 TAZ
      Sent 0 notes, received 1 notes, 1 memos
      Output 1 (Ironwood)
        Value:   0.00100000 TAZ [(Change)]
        Received by account: <uuid> (<name>)
        To: <address>
        Memo: Memo::Text("INV-1")
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal

ZATOSHI_PER_ZEC = Decimal(100_000_000)

_TXID = re.compile(r"^([0-9a-f]{64})\s*$")
_MINED = re.compile(r"^\s+Mined:\s+(\d+)\s+\((.*)\)\s*$")
_UNMINED = re.compile(r"^\s+(Unmined|Expired)\s+\(expiry height:\s*(\S+)\)\s*$")
_OUTPUT = re.compile(r"^\s+Output\s+(\d+)\s+\((\w+)\)\s*$")
_VALUE = re.compile(r"^\s+Value:\s+(-?[\d.]+)\s+\w+(\s+\(Change\))?\s*$")
_RECEIVED_BY = re.compile(r"^\s+Received by account:\s+([0-9a-f-]{36})")
_TO = re.compile(r"^\s+To:\s+(\S+)\s*$")
_MEMO = re.compile(r"^\s+Memo:\s+(.*)$")
# Время блока, как его печатает devtool: `2026-12-17 9:04:23.0 +00:00:00`
_BLOCK_TIME = re.compile(r"^(\d{4})-(\d{2})-(\d{2}) (\d{1,2}):(\d{2}):(\d{2})(?:\.\d+)?(?: ([+-])(\d{2}):(\d{2})(?::\d{2})?)?$")


@dataclass
class TxOutput:
    index: int
    pool: str
    zatoshi: int = 0
    is_change: bool = False
    received_by: str | None = None
    to_address: str | None = None
    memo: str | None = None


@dataclass
class WalletTx:
    txid: str
    mined_height: int | None = None
    block_time: str | None = None
    status: str = "mined"  # mined | unmined | expired
    mined_at: datetime | None = None  # время блока в UTC: по нему датируется доход
    outputs: list[TxOutput] = field(default_factory=list)

    def incoming(self) -> list[TxOutput]:
        """Выходы, которые пришли на кошелёк (не сдача самому себе)."""
        return [o for o in self.outputs if o.received_by and not o.is_change]


def _to_zatoshi(text: str) -> int:
    return int((Decimal(text) * ZATOSHI_PER_ZEC).to_integral_value())


def parse_block_time(text: str) -> datetime | None:
    """Время блока из вывода devtool -> datetime в UTC; None, если формат незнаком."""
    m = _BLOCK_TIME.match(text.strip())
    if not m:
        return None
    try:
        local = datetime(*(int(x) for x in m.groups()[:6]))
    except ValueError:
        return None
    offset = timedelta(hours=int(m.group(8) or 0), minutes=int(m.group(9) or 0))
    return (local - offset if m.group(7) != "-" else local + offset).replace(tzinfo=timezone.utc)


def parse_memo(raw: str) -> str | None:
    """`Memo::Text("...")` -> текст; пустые/бинарные memo -> None."""
    raw = raw.strip()
    m = re.match(r'^(?:Memo::)?Text\("(.*)"\)$', raw, re.DOTALL)
    if not m:
        return None
    return _unescape_rust_debug(m.group(1))


def _unescape_rust_debug(s: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch != "\\" or i + 1 >= len(s):
            out.append(ch)
            i += 1
            continue
        nxt = s[i + 1]
        simple = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "\\": "\\", '"': '"', "'": "'"}
        if nxt in simple:
            out.append(simple[nxt])
            i += 2
        elif nxt == "u" and s[i + 2 : i + 3] == "{":
            end = s.index("}", i)
            out.append(chr(int(s[i + 3 : end], 16)))
            i = end + 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def parse_list_tx(text: str) -> list[WalletTx]:
    txs: list[WalletTx] = []
    tx: WalletTx | None = None
    out: TxOutput | None = None
    for line in text.splitlines():
        if m := _TXID.match(line):
            tx = WalletTx(txid=m.group(1))
            txs.append(tx)
            out = None
            continue
        if tx is None:
            continue
        if m := _MINED.match(line):
            tx.mined_height = int(m.group(1))
            tx.block_time = m.group(2)
            tx.mined_at = parse_block_time(m.group(2))
            tx.status = "mined"
        elif m := _UNMINED.match(line):
            tx.status = m.group(1).lower()
        elif m := _OUTPUT.match(line):
            out = TxOutput(index=int(m.group(1)), pool=m.group(2))
            tx.outputs.append(out)
        elif out is not None and (m := _VALUE.match(line)):
            out.zatoshi = _to_zatoshi(m.group(1))
            out.is_change = bool(m.group(2))
        elif out is not None and (m := _RECEIVED_BY.match(line)):
            out.received_by = m.group(1)
        elif out is not None and (m := _TO.match(line)):
            out.to_address = m.group(1)
        elif out is not None and (m := _MEMO.match(line)):
            out.memo = parse_memo(m.group(1))
    return txs
