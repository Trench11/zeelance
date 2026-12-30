"""SQLite-хранилище. Ключ просмотра в базе НЕ хранится: в обычном режиме он живёт только
в view-only кошельке devtool, в приватном — только в браузере пользователя."""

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
    txid        TEXT NOT NULL,
    out_index   INTEGER NOT NULL,
    tg_id       INTEGER NOT NULL,
    invoice_id  INTEGER,
    zat         INTEGER NOT NULL,
    memo        TEXT,
    address     TEXT,
    height      INTEGER,
    seen_at     TEXT NOT NULL,
    rate_kzt    REAL NOT NULL,
    notified    INTEGER NOT NULL DEFAULT 0,
    block_time  TEXT,
    rate_source TEXT,
    final       INTEGER NOT NULL DEFAULT 0,
    seen_notified INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (tg_id, txid, out_index)
);
-- Приватный режим: адреса под счета присылает страница (ключ есть только у неё)
CREATE TABLE IF NOT EXISTS address_pool (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id      INTEGER NOT NULL,
    address    TEXT NOT NULL UNIQUE,
    div_index  TEXT NOT NULL,
    invoice_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS address_pool_free ON address_pool (tg_id, invoice_id);
"""

# Колонки, которых нет в старых базах: (таблица, колонка, определение)
MIGRATIONS = (
    ("invoices", "client_token", "TEXT"),
    ("invoices", "client_chat", "INTEGER"),
    ("users", "mode", "TEXT NOT NULL DEFAULT 'hosted'"),  # hosted | private
    ("users", "page_token_hash", "TEXT"),  # SHA-256 токена страницы; сам токен не хранится
    ("payments", "block_time", "TEXT"),  # время блока (UTC); NULL у старых записей
    ("payments", "rate_source", "TEXT"),  # block — курс на время блока; detection — на момент обнаружения
    # 1 — платёж набрал нужное число подтверждений и засчитан; 0 — в мемпуле или в слишком свежем блоке
    ("payments", "final", "INTEGER NOT NULL DEFAULT 0"),
    ("payments", "seen_notified", "INTEGER NOT NULL DEFAULT 0"),  # «платёж в блоке, k из N» уже отправлено
    ("invoices", "created_height", "INTEGER"),  # высота сети в момент выставления счёта; NULL, если узел молчал
)

# В старых базах ключ платежа — (txid, out_index) на всех пользователей сразу. В приватном режиме
# платежи сообщает страница, и чужая страница могла бы «занять» чужой платёж. Ключ делаем личным.
PAYMENTS_REKEY = """
BEGIN;
CREATE TABLE payments_rekey (
    txid        TEXT NOT NULL,
    out_index   INTEGER NOT NULL,
    tg_id       INTEGER NOT NULL,
    invoice_id  INTEGER,
    zat         INTEGER NOT NULL,
    memo        TEXT,
    address     TEXT,
    height      INTEGER,
    seen_at     TEXT NOT NULL,
    rate_kzt    REAL NOT NULL,
    notified    INTEGER NOT NULL DEFAULT 0,
    block_time  TEXT,
    rate_source TEXT,
    final       INTEGER NOT NULL DEFAULT 0,
    seen_notified INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (tg_id, txid, out_index)
);
INSERT INTO payments_rekey (txid, out_index, tg_id, invoice_id, zat, memo, address, height, seen_at, rate_kzt,
                            notified, block_time, rate_source, final, seen_notified)
    SELECT txid, out_index, tg_id, invoice_id, zat, memo, address, height, seen_at, rate_kzt,
           notified, block_time, rate_source, final, seen_notified FROM payments;
DROP TABLE payments;
ALTER TABLE payments_rekey RENAME TO payments;
COMMIT;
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
        for table, col, typ in MIGRATIONS:  # миграция старой базы
            if col not in {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
                if (table, col) == ("payments", "final"):
                    # до появления подтверждений платёж в блоке сразу считался полученным: историю не меняем
                    self.conn.execute("UPDATE payments SET final = 1 WHERE height IS NOT NULL")
        self.conn.commit()
        key = {r[1] for r in self.conn.execute("PRAGMA table_info(payments)") if r[5]}
        if "tg_id" not in key:  # одна транзакция: либо таблица пересобрана целиком, либо не тронута
            try:
                self.conn.executescript(PAYMENTS_REKEY)
            except sqlite3.Error:
                self.conn.rollback()
                raise

    # --- users -----------------------------------------------------------
    def user(self, tg_id: int) -> sqlite3.Row:
        self.conn.execute("INSERT OR IGNORE INTO users (tg_id) VALUES (?)", (tg_id,))
        self.conn.commit()
        return self.conn.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,)).fetchone()

    def has_user(self, tg_id: int) -> bool:
        """Есть ли запись о пользователе. В отличие от user() ничего не создаёт."""
        return self.conn.execute("SELECT 1 FROM users WHERE tg_id = ?", (tg_id,)).fetchone() is not None

    def set_lang(self, tg_id: int, lang: str) -> None:
        self.user(tg_id)
        self.conn.execute("UPDATE users SET lang = ? WHERE tg_id = ?", (lang, tg_id))
        self.conn.commit()

    def set_wallet(self, tg_id: int, wallet: str) -> None:
        self.user(tg_id)
        self.conn.execute("UPDATE users SET wallet = ?, connected_at = ? WHERE tg_id = ?", (wallet, iso(now_utc()), tg_id))
        self.conn.commit()

    def connected_users(self) -> list[sqlite3.Row]:
        """Кого проверяет серверный наблюдатель: в приватном режиме платежи видит только страница."""
        return self.conn.execute("SELECT * FROM users WHERE wallet IS NOT NULL AND mode = 'hosted'").fetchall()

    # --- отключение (/disconnect) -------------------------------------------
    def wallet_of(self, tg_id: int) -> str | None:
        """Имя кошелька на сервере или None. В отличие от user() не создаёт запись о пользователе."""
        row = self.conn.execute("SELECT wallet FROM users WHERE tg_id = ?", (tg_id,)).fetchone()
        return row["wallet"] if row else None

    def clear_wallet(self, tg_id: int) -> None:
        """Ключа этого пользователя на сервере больше нет. Вызывать только после удаления каталога кошелька.

        Режим, токен страницы и пул адресов не трогаем: пользователю приватного режима они нужны.
        """
        self.conn.execute("UPDATE users SET wallet = NULL, connected_at = NULL WHERE tg_id = ?", (tg_id,))
        self.conn.commit()

    def expire_open_invoices(self, tg_id: int, now: datetime) -> int:
        """Закрыть неоплаченные счета так же, как их закрывает срок: expires_at = сейчас.

        Статус не меняем: такой счёт показывается как просроченный, а платёж, который всё же
        найдётся позже, засчитается с пометкой «после срока». Возвращает число закрытых счетов.
        """
        cur = self.conn.execute(
            "UPDATE invoices SET expires_at = ? WHERE tg_id = ? AND status NOT IN ('paid', 'overpaid') AND expires_at > ?",
            (iso(now), tg_id, iso(now)),
        )
        self.conn.commit()
        return cur.rowcount

    def forget_user(self, tg_id: int) -> dict[str, int]:
        """Удалить всё, что база знает о пользователе: платежи, адреса страницы, счета, саму запись
        (язык, режим, хеш токена страницы) и его чат в чужих счетах, которые он открывал как заказчик.

        Возвращает, сколько чего удалено. Новая таблица с tg_id должна попасть и сюда.
        """
        self.conn.execute("PRAGMA secure_delete = ON")  # удалённые строки затираются нулями в файле базы
        counts = {
            "payments": self.conn.execute("DELETE FROM payments WHERE tg_id = ?", (tg_id,)).rowcount,
            "addresses": self.conn.execute("DELETE FROM address_pool WHERE tg_id = ?", (tg_id,)).rowcount,
            "invoices": self.conn.execute("DELETE FROM invoices WHERE tg_id = ?", (tg_id,)).rowcount,
        }
        self.conn.execute("UPDATE invoices SET client_chat = NULL WHERE client_chat = ?", (tg_id,))
        self.conn.execute("DELETE FROM users WHERE tg_id = ?", (tg_id,))
        self.conn.commit()
        return counts

    def set_mode(self, tg_id: int, mode: str) -> None:
        if mode not in ("hosted", "private"):
            raise ValueError("bad mode")
        self.user(tg_id)
        self.conn.execute("UPDATE users SET mode = ? WHERE tg_id = ?", (mode, tg_id))
        self.conn.commit()

    def set_page_token(self, tg_id: int, token_hash: str | None) -> None:
        """Новый токен страницы (None — отозвать). Свободные адреса старой ссылки выбрасываем:
        их могла прислать не та страница."""
        self.user(tg_id)
        self.conn.execute("UPDATE users SET page_token_hash = ? WHERE tg_id = ?", (token_hash, tg_id))
        self.conn.execute("DELETE FROM address_pool WHERE tg_id = ? AND invoice_id IS NULL", (tg_id,))
        self.conn.commit()

    def user_by_token_hash(self, token_hash: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM users WHERE page_token_hash = ?", (token_hash,)).fetchone()

    # --- пул адресов приватного режима ----------------------------------------
    def pool_add(self, tg_id: int, items: list[tuple[str, str]]) -> int:
        """Добавить (адрес, индекс диверсификатора). Повторы и чужие адреса пропускаются. Возвращает число новых."""
        added = 0
        for address, div_index in items:
            if self.conn.execute("SELECT 1 FROM invoices WHERE address = ?", (address,)).fetchone():
                continue
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO address_pool (tg_id, address, div_index, created_at) VALUES (?, ?, ?, ?)",
                (tg_id, address, div_index, iso(now_utc())),
            )
            added += cur.rowcount
        self.conn.commit()
        return added

    def pool_free(self, tg_id: int) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) FROM address_pool WHERE tg_id = ? AND invoice_id IS NULL", (tg_id,)
        ).fetchone()[0]

    def pool_next(self, tg_id: int) -> str | None:
        """Следующий свободный адрес (в порядке поступления) или None, если пул пуст."""
        row = self.conn.execute(
            "SELECT address FROM address_pool WHERE tg_id = ? AND invoice_id IS NULL ORDER BY id LIMIT 1", (tg_id,)
        ).fetchone()
        return row["address"] if row else None

    def pool_assign(self, address: str, invoice_id: int) -> None:
        self.conn.execute("UPDATE address_pool SET invoice_id = ? WHERE address = ?", (invoice_id, address))
        self.conn.commit()

    def pool_has(self, tg_id: int, address: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM address_pool WHERE tg_id = ? AND address = ?", (tg_id, address)
        ).fetchone() is not None

    # --- invoices --------------------------------------------------------
    def next_number(self, tg_id: int) -> str:
        n = self.conn.execute("SELECT COUNT(*) FROM invoices WHERE tg_id = ?", (tg_id,)).fetchone()[0]
        return f"INV-{n + 1:04d}"

    def add_invoice(self, tg_id: int, number: str, description: str, amount_kzt: int, rate_kzt: float,
                    amount_zat: int, address: str, created_at: datetime, expires_at: datetime,
                    created_height: int | None = None) -> int:
        """created_height — высота сети в момент выставления: раньше этого блока платежа быть не может."""
        cur = self.conn.execute(
            "INSERT INTO invoices (tg_id, number, description, amount_kzt, rate_kzt, amount_zat, address, created_at,"
            " expires_at, created_height) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (tg_id, number, description, amount_kzt, rate_kzt, amount_zat, address, iso(created_at), iso(expires_at),
             created_height),
        )
        self.conn.commit()
        return cur.lastrowid

    def invoices_to_scan(self, tg_id: int, expired_after: datetime) -> list[sqlite3.Row]:
        """Счета, платёж по которым страница ещё может найти: не закрытые и не просроченные давно."""
        return self.conn.execute(
            "SELECT id, created_height, created_at FROM invoices"
            " WHERE tg_id = ? AND status NOT IN ('paid', 'overpaid') AND expires_at >= ?",
            (tg_id, iso(expired_after)),
        ).fetchall()

    def set_created_height(self, invoice_id: int, height: int) -> None:
        """Записать оценку высоты счёту, у которого её нет. Уже записанную высоту не меняет."""
        self.conn.execute("UPDATE invoices SET created_height = ? WHERE id = ? AND created_height IS NULL",
                          (height, invoice_id))
        self.conn.commit()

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

    def invoices_by_state(self, tg_id: int, final: bool, limit: int) -> list[sqlite3.Row]:
        """Закрытые (paid/overpaid) или ещё не закрытые счета, новые сверху."""
        op = "IN" if final else "NOT IN"
        return self.conn.execute(
            f"SELECT * FROM invoices WHERE tg_id = ? AND status {op} ('paid', 'overpaid') ORDER BY id DESC LIMIT ?",
            (tg_id, limit),
        ).fetchall()

    def update_invoice(self, invoice_id: int, status: str, paid_zat: int, late: bool) -> None:
        self.conn.execute("UPDATE invoices SET status = ?, paid_zat = ?, late = ? WHERE id = ?", (status, paid_zat, int(late), invoice_id))
        self.conn.commit()

    # --- payments --------------------------------------------------------
    def upsert_payment(self, txid: str, out_index: int, tg_id: int, invoice_id: int | None, zat: int,
                       memo: str | None, address: str | None, height: int | None, rate_kzt: float,
                       block_time: str | None = None, rate_source: str | None = None,
                       final: bool | None = None) -> bool:
        """True, если платёж новый. block_time — время блока, по нему датируется доход.

        final — платёж набрал нужное число подтверждений (None: любой платёж в блоке, как было до
        подтверждений). Засчитанная запись больше не меняется; незасчитанная повторяет источник:
        высота может появиться или смениться (тогда курс берётся заново), а запись — стать засчитанной.
        """
        key = (tg_id, txid, out_index)
        where = " WHERE tg_id = ? AND txid = ? AND out_index = ?"
        is_final = height is not None and (final is None or final)
        existing = self.conn.execute("SELECT height, final FROM payments" + where, key).fetchone()
        if existing is None:
            self.conn.execute(
                "INSERT INTO payments (txid, out_index, tg_id, invoice_id, zat, memo, address, height, seen_at, rate_kzt,"
                " block_time, rate_source, final) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (txid, out_index, tg_id, invoice_id, zat, memo, address, height, iso(now_utc()), rate_kzt,
                 block_time, rate_source, int(is_final)),
            )
            self.conn.commit()
            return True
        if height is None:
            return False
        if existing["height"] != height:
            # платёж попал в блок (был в мемпуле) или переехал в другой блок после реорганизации цепочки
            self.conn.execute("UPDATE payments SET height = ?, block_time = ?" + where, (height, block_time, *key))
            if rate_source is not None and (existing["height"] is None or not existing["final"]):
                self.conn.execute("UPDATE payments SET rate_kzt = ?, rate_source = ?" + where, (rate_kzt, rate_source, *key))
        if is_final and not existing["final"]:
            self.conn.execute("UPDATE payments SET final = 1" + where, key)
        self.conn.commit()
        return False

    def payment_needs_quote(self, tg_id: int, txid: str, height: int) -> bool:
        """Нужен ли курс на время блока: платежа ещё нет в базе или незасчитанная запись стоит на другой высоте."""
        rows = self.conn.execute("SELECT height, final FROM payments WHERE tg_id = ? AND txid = ?", (tg_id, txid)).fetchall()
        return not rows or any(r["height"] is None or (not r["final"] and r["height"] != height) for r in rows)

    def nonfinal_payments(self, tg_id: int, mined_only: bool = False) -> list[sqlite3.Row]:
        """Платежи, которые ещё не засчитаны: в мемпуле или в слишком свежем блоке."""
        extra = " AND height IS NOT NULL" if mined_only else ""
        return self.conn.execute(
            f"SELECT * FROM payments WHERE tg_id = ? AND final = 0{extra} ORDER BY height, txid, out_index", (tg_id,)
        ).fetchall()

    def users_with_unconfirmed(self) -> list[int]:
        """У кого есть платежи в блоке, которые ещё ждут подтверждений."""
        rows = self.conn.execute("SELECT DISTINCT tg_id FROM payments WHERE final = 0 AND height IS NOT NULL ORDER BY tg_id")
        return [r["tg_id"] for r in rows]

    def finalize_payment(self, tg_id: int, txid: str, out_index: int, height: int) -> bool:
        """Засчитать платёж, если он всё ещё записан на этой высоте (пока шла сверка, запись могла измениться)."""
        cur = self.conn.execute(
            "UPDATE payments SET final = 1 WHERE tg_id = ? AND txid = ? AND out_index = ? AND height = ? AND final = 0",
            (tg_id, txid, out_index, height))
        self.conn.commit()
        return cur.rowcount > 0

    def unmine_payment(self, tg_id: int, txid: str, out_index: int) -> None:
        """Блок с платежом выпал из цепочки, транзакция снова ждёт блока. Засчитанные записи не трогаем."""
        self.conn.execute(
            "UPDATE payments SET height = NULL, block_time = NULL, rate_source = NULL, seen_notified = 0"
            " WHERE tg_id = ? AND txid = ? AND out_index = ? AND final = 0", (tg_id, txid, out_index))
        self.conn.commit()

    def delete_payment(self, tg_id: int, txid: str, out_index: int, height: int | None = None) -> bool:
        """Убрать незасчитанный платёж из учёта. Если он появится в другом блоке, запишется заново.

        height — удалить, только если запись всё ещё на этой высоте. True, если запись удалена.
        """
        sql, args = "DELETE FROM payments WHERE tg_id = ? AND txid = ? AND out_index = ? AND final = 0", [tg_id, txid, out_index]
        if height is not None:
            sql, args = sql + " AND height = ?", args + [height]
        cur = self.conn.execute(sql, args)
        self.conn.commit()
        return cur.rowcount > 0

    def mark_seen(self, tg_id: int, txid: str, out_index: int) -> None:
        self.conn.execute("UPDATE payments SET seen_notified = 1 WHERE tg_id = ? AND txid = ? AND out_index = ?",
                          (tg_id, txid, out_index))
        self.conn.commit()

    def pending_by_invoice(self, tg_id: int) -> dict[int, tuple[int, int | None]]:
        """{счёт: (сумма незасчитанных платежей, высота самого свежего из них)}; высота None — есть платёж в мемпуле."""
        rows = self.conn.execute(
            "SELECT invoice_id, SUM(zat) AS zat, MAX(height) AS height, SUM(height IS NULL) AS unmined FROM payments"
            " WHERE tg_id = ? AND final = 0 AND invoice_id IS NOT NULL GROUP BY invoice_id", (tg_id,))
        return {r["invoice_id"]: (r["zat"], None if r["unmined"] else r["height"]) for r in rows}

    def payment_exists(self, tg_id: int, txid: str, out_index: int) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM payments WHERE tg_id = ? AND txid = ? AND out_index = ?", (tg_id, txid, out_index)
        ).fetchone() is not None

    def payments_for_invoice(self, invoice_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM payments WHERE invoice_id = ? ORDER BY seen_at", (invoice_id,)).fetchall()

    def unnotified_orphans(self, tg_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM payments WHERE tg_id = ? AND invoice_id IS NULL AND notified = 0 AND final = 1", (tg_id,)
        ).fetchall()

    def mark_notified(self, tg_id: int, txid: str, out_index: int) -> None:
        self.conn.execute("UPDATE payments SET notified = 1 WHERE tg_id = ? AND txid = ? AND out_index = ?",
                          (tg_id, txid, out_index))
        self.conn.commit()

    def income(self, tg_id: int, since: str, until: str) -> list[dict]:
        """Засчитанные (набравшие подтверждения) входящие за период [since, until) для отчёта.

        Дата дохода (paid_at) — время блока; у старых записей без него — момент, когда бот увидел платёж.
        """
        rows = self.conn.execute(
            "SELECT p.*, COALESCE(p.block_time, p.seen_at) AS paid_at, i.number, i.description, i.amount_kzt"
            " FROM payments p LEFT JOIN invoices i ON i.id = p.invoice_id"
            " WHERE p.tg_id = ? AND p.height IS NOT NULL AND p.final = 1"
            " AND COALESCE(p.block_time, p.seen_at) >= ? AND COALESCE(p.block_time, p.seen_at) < ?"
            " ORDER BY paid_at, p.txid, p.out_index",
            (tg_id, since, until),
        ).fetchall()
        return [dict(r) for r in rows]
