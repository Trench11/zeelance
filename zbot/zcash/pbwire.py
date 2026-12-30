"""Минимальный разбор protobuf «по проводу» — ровно столько, сколько нужно для CompactBlock.

Сгенерированный код и protoc не нужны: достаём высоту, время блока и txid транзакций.
Номера полей — из web/core/proto/compact_formats.proto (lightwallet-protocol v0.5.0).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass


def varint(n: int) -> bytes:
    out = bytearray()
    while n > 0x7F:
        out.append(n & 0x7F | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if pos >= len(buf) or shift > 63:
            raise ValueError("bad varint")
        byte = buf[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7


def fields(buf: bytes) -> Iterator[tuple[int, int | bytes]]:
    """(номер поля, значение): int для varint/fixed, bytes для вложенных сообщений и строк."""
    pos = 0
    while pos < len(buf):
        key, pos = read_varint(buf, pos)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, pos = read_varint(buf, pos)
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            value, pos = int.from_bytes(buf[pos:pos + size], "little"), pos + size
        elif wire == 2:
            size, pos = read_varint(buf, pos)
            value, pos = buf[pos:pos + size], pos + size
        else:
            raise ValueError(f"unsupported wire type {wire}")
        if pos > len(buf):
            raise ValueError("truncated message")
        yield number, value


def message(*parts: tuple[int, int | bytes]) -> bytes:
    """Собрать сообщение из (номер поля, int | bytes) — для крошечных запросов к lightwalletd."""
    out = bytearray()
    for number, value in parts:
        if isinstance(value, int):
            out += varint(number << 3) + varint(value)
        else:
            out += varint(number << 3 | 2) + varint(len(value)) + value
    return bytes(out)


def frame(raw_blocks: list[bytes]) -> bytes:
    """Блоки подряд, перед каждым — его длина (varint). Так их читает scan_blocks."""
    return b"".join(varint(len(raw)) + raw for raw in raw_blocks)


def split_frames(data: bytes) -> list[bytes]:
    out, pos = [], 0
    while pos < len(data):
        size, pos = read_varint(data, pos)
        if pos + size > len(data):
            raise ValueError("truncated frame")
        out.append(data[pos:pos + size])
        pos += size
    return out


@dataclass(frozen=True)
class BlockInfo:
    height: int
    time: int  # Unix-время блока; 0, если сервер его не прислал
    txids: frozenset[str]  # hex в порядке отображения (как в обозревателях блоков)


def block_info(raw: bytes) -> BlockInfo:
    """CompactBlock: height = 2, time = 5, vtx = 7; CompactTx: txid = 2 (в порядке протокола)."""
    height = time = 0
    txids = set()
    for number, value in fields(raw):
        if number == 2 and isinstance(value, int):
            height = value
        elif number == 5 and isinstance(value, int):
            time = value
        elif number == 7 and isinstance(value, bytes):
            for n, v in fields(value):
                if n == 2 and isinstance(v, bytes):
                    txids.add(v[::-1].hex())
    return BlockInfo(height, time, frozenset(txids))
