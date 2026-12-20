"""SQLite-хранилище. Ключ просмотра в базе НЕ хранится: он живёт только в view-only кошельке devtool."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    tg_id        INTEGER PRIMARY KEY,
    lang         TEXT NOT NULL DEFAULT 'ru',
    wallet       TEXT,
    connected_at TEXT
);
CREATE TABLE IF NOT EXISTS invoices (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id       INTEGER NOT NULL,
    number      TEXT NOT NULL,
    description TEXT NOT NULL,
    amount_kzt  INTEGER NOT NULL,
    rate_kzt    REAL NOT NULL,
    amount_zat  INTEGER NOT NULL,
    address     TEXT NOT NULL UNIQUE,
    status      TEXT NOT NULL DEFAULT 'open',
    paid_zat    INTEGER NOT NULL DEFAULT 0,
    late        INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    UNIQUE (tg_id, number)
);
CREATE TABLE IF NOT EXISTS payments (
    txid       TEXT NOT NULL,
    out_index  INTEGER NOT NULL,
    tg_id      INTEGER NOT NULL,
    invoice_id INTEGER,
    zat        INTEGER NOT NULL,
    memo       TEXT,
    address    TEXT,
    height     INTEGER,
    seen_at    TEXT NOT NULL,
    rate_kzt   REAL NOT NULL,
    notified   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (txid, out_index)
);
"""


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def parse_iso(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


class DB:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(invoices)")}
        for col, typ in (("client_token", "TEXT"), ("client_chat", "INTEGER")):
            if col not in cols:  # миграция старой базы
                self.conn.execute(f"ALTER TABLE invoices ADD COLUMN {col} {typ}")
        self.conn.commit()

    # --- users -----------------------------------------------------------
    def user(self, tg_id: int) -> sqlite3.Row:
        self.conn.execute("INSERT OR IGNORE INTO users (tg_id) VALUES (?)", (tg_id,))
        self.conn.commit()
        return self.conn.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,)).fetchone()

    def set_lang(self, tg_id: int, lang: str) -> None:
        self.user(tg_id)
        self.conn.execute("UPDATE users SET lang = ? WHERE tg_id = ?", (lang, tg_id))
        self.conn.commit()

    def set_wallet(self, tg_id: int, wallet: str) -> None:
        self.user(tg_id)
        self.conn.execute("UPDATE users SET wallet = ?, connected_at = ? WHERE tg_id = ?", (wallet, iso(now_utc()), tg_id))
        self.conn.commit()

    def connected_users(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM users WHERE wallet IS NOT NULL").fetchall()

    # --- invoices --------------------------------------------------------
    def next_number(self, tg_id: int) -> str:
        n = self.conn.execute("SELECT COUNT(*) FROM invoices WHERE tg_id = ?", (tg_id,)).fetchone()[0]
        return f"INV-{n + 1:04d}"

    def add_invoice(self, tg_id: int, number: str, description: str, amount_kzt: int, rate_kzt: float,
                    amount_zat: int, address: str, created_at: datetime, expires_at: datetime) -> int:
        cur = self.conn.execute(
            "INSERT INTO invoices (tg_id, number, description, amount_kzt, rate_kzt, amount_zat, address, created_at, expires_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (tg_id, number, description, amount_kzt, rate_kzt, amount_zat, address, iso(created_at), iso(expires_at)),
        )
        self.conn.commit()
        return cur.lastrowid

    def invoice_by_address(self, tg_id: int, address: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM invoices WHERE tg_id = ? AND address = ?", (tg_id, address)).fetchone()

    def invoice_by_number(self, tg_id: int, number: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM invoices WHERE tg_id = ? AND number = ?", (tg_id, number.upper())).fetchone()

    def set_client_token(self, invoice_id: int, token: str) -> None:
        self.conn.execute("UPDATE invoices SET client_token = ? WHERE id = ?", (token, invoice_id))
        self.conn.commit()

    def invoice_by_token(self, token: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM invoices WHERE client_token = ?", (token,)).fetchone()

    def set_client_chat(self, invoice_id: int, chat_id: int) -> None:
        self.conn.execute("UPDATE invoices SET client_chat = ? WHERE id = ?", (chat_id, invoice_id))
        self.conn.commit()

    def invoice(self, invoice_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()

    def invoices(self, tg_id: int, limit: int = 20) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM invoices WHERE tg_id = ? ORDER BY id DESC LIMIT ?", (tg_id, limit)).fetchall()

    def update_invoice(self, invoice_id: int, status: str, paid_zat: int, late: bool) -> None:
        self.conn.execute("UPDATE invoices SET status = ?, paid_zat = ?, late = ? WHERE id = ?", (status, paid_zat, int(late), invoice_id))
        self.conn.commit()

    # --- payments --------------------------------------------------------
    def upsert_payment(self, txid: str, out_index: int, tg_id: int, invoice_id: int | None, zat: int,
                       memo: str | None, address: str | None, height: int | None, rate_kzt: float) -> bool:
        """True, если платёж новый."""
        existing = self.conn.execute("SELECT height FROM payments WHERE txid = ? AND out_index = ?", (txid, out_index)).fetchone()
        if existing is None:
            self.conn.execute(
                "INSERT INTO payments (txid, out_index, tg_id, invoice_id, zat, memo, address, height, seen_at, rate_kzt)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (txid, out_index, tg_id, invoice_id, zat, memo, address, height, iso(now_utc()), rate_kzt),
            )
            self.conn.commit()
            return True
        if existing["height"] is None and height is not None:
            self.conn.execute("UPDATE payments SET height = ? WHERE txid = ? AND out_index = ?", (height, txid, out_index))
            self.conn.commit()
        return False

    def payments_for_invoice(self, invoice_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM payments WHERE invoice_id = ? ORDER BY seen_at", (invoice_id,)).fetchall()

    def unnotified_orphans(self, tg_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM payments WHERE tg_id = ? AND invoice_id IS NULL AND notified = 0 AND height IS NOT NULL", (tg_id,)
        ).fetchall()

    def mark_notified(self, txid: str, out_index: int) -> None:
        self.conn.execute("UPDATE payments SET notified = 1 WHERE txid = ? AND out_index = ?", (txid, out_index))
        self.conn.commit()

    def income(self, tg_id: int, since: str, until: str) -> list[dict]:
        """Подтверждённые входящие за период [since, until) для отчёта."""
        rows = self.conn.execute(
            "SELECT p.*, i.number, i.description, i.amount_kzt FROM payments p"
            " LEFT JOIN invoices i ON i.id = p.invoice_id"
            " WHERE p.tg_id = ? AND p.height IS NOT NULL AND p.seen_at >= ? AND p.seen_at < ?"
            " ORDER BY p.seen_at",
            (tg_id, since, until),
        ).fetchall()
        return [dict(r) for r in rows]
