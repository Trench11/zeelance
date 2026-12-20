"""Декларация, чек заказчику и три языка."""

import string
from datetime import datetime, timedelta, timezone

from zbot.db import DB
from zbot.ledger import ZAT, income_by_month, tax_csv
from zbot.texts import LANGS, T, t


def test_every_text_has_three_languages_with_same_placeholders():
    for key, variants in T.items():
        assert set(variants) == set(LANGS), key
        fields = [{f[1] for f in string.Formatter().parse(v) if f[1]} for v in variants.values()]
        assert all(f == fields[0] for f in fields), key


def test_kazakh_text_is_used():
    assert "Тіл" in t("lang_set", "kk")
    assert t("lang_set", "xx") == t("lang_set", "ru")  # неизвестный язык -> русский


def test_income_by_month_and_tax_csv():
    rows = [
        {"seen_at": "2026-11-03 10:00:00", "zat": ZAT // 10, "rate_kzt": 300_000},  # 30 000 ₸
        {"seen_at": "2026-12-01 10:00:00", "zat": ZAT // 20, "rate_kzt": 320_000},  # 16 000 ₸
        {"seen_at": "2026-12-15 10:00:00", "zat": ZAT // 20, "rate_kzt": 300_000},  # 15 000 ₸
    ]
    months = income_by_month(rows)
    assert months == {"2026-11": (1, 30_000.0), "2026-12": (2, 31_000.0)}
    csv_text = tax_csv("2026-H2", months)
    assert "2026-H2,TOTAL,3,61000.00" in csv_text
    assert "2026-H2,TAX_4%,,2440.00" in csv_text


def test_client_token_links_invoice_to_client_chat():
    db = DB(":memory:")
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    inv_id = db.add_invoice(1, "INV-0001", "Logo", 15000, 300000.0, 5_000_000, "utest1abc", now, now + timedelta(days=1))
    db.set_client_token(inv_id, "tok_ABC123xyz")
    inv = db.invoice_by_token("tok_ABC123xyz")
    assert inv["id"] == inv_id and inv["client_chat"] is None
    db.set_client_chat(inv_id, 777)
    assert db.invoice(inv_id)["client_chat"] == 777
    assert db.invoice_by_token("nope") is None
