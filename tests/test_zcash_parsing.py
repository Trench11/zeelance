from pathlib import Path

import pytest

from zbot.zcash.listtx import parse_list_tx, parse_memo
from zbot.zcash.zip321 import encode_memo, format_zec, payment_uri

FIXTURES = Path(__file__).parent / "fixtures"
INVOICE_ADDR = (
    "utest1lha70973k0d2hx7cg65mnk7uvd7vr05a7508wgku9rzvwxs8xkchnz0kg48zft7vsa506r8qe3mr398"
    "ammx3uw2ckcnwxqpjsym52ly0"
)


# --- ZIP-321 ---------------------------------------------------------------

def test_format_zec_strips_trailing_zeros():
    assert format_zec(100_000) == "0.001"
    assert format_zec(100_000_000) == "1"
    assert format_zec(1) == "0.00000001"


def test_format_zec_rejects_non_positive():
    with pytest.raises(ValueError):
        format_zec(0)


def test_memo_is_base64url_without_padding():
    # Совпадает с memo, который мы реально отправили в testnet 17.12
    assert encode_memo("INV-1") == "SU5WLTE"


def test_memo_too_long_is_rejected():
    with pytest.raises(ValueError):
        encode_memo("я" * 300)  # 600 байт в UTF-8


def test_payment_uri():
    uri = payment_uri(INVOICE_ADDR, 100_000, memo="INV-1", message="Логотип")
    assert uri.startswith(f"zcash:{INVOICE_ADDR}?amount=0.001&memo=SU5WLTE&message=")
    assert " " not in uri


def test_memo_not_allowed_for_transparent_address():
    with pytest.raises(ValueError):
        payment_uri("tmXXXX", 1000, memo="INV-1")


# --- list-tx ----------------------------------------------------------------

def test_parse_real_testnet_payment():
    txs = parse_list_tx((FIXTURES / "list_tx_watch.txt").read_text(encoding="utf-8"))
    assert len(txs) == 1
    tx = txs[0]
    assert tx.txid == "209436330dfd5cbb897bc662de4aa661528555b1012e40b5b79bc751d91691fe"
    assert tx.mined_height == 4755014
    assert tx.status == "mined"
    [out] = tx.incoming()
    assert out.pool == "Ironwood"
    assert out.zatoshi == 100_000
    assert out.to_address == INVOICE_ADDR
    assert out.memo == "INV-1"


def test_parse_unmined_and_change():
    text = """
aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
   Unmined (expiry height: 4760000)
    Amount:  -0.00102000 TAZ
  Output 0 (Ironwood)
    Value:   0.12398000 TAZ (Change)
    Received by account: 20a1f875-9420-43d3-b617-81e252c46a0a (x)
"""
    [tx] = parse_list_tx(text)
    assert tx.status == "unmined"
    assert tx.mined_height is None
    assert tx.incoming() == []  # сдача не считается входящим платежом


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('Memo::Text("INV-1")', "INV-1"),
        ('Text("Счёт №5")', "Счёт №5"),
        ('Memo::Text("a\\"b\\nc")', 'a"b\nc'),
        ("Memo::Empty", None),
        ("Memo::Arbitrary([1, 2])", None),
    ],
)
def test_parse_memo(raw, expected):
    assert parse_memo(raw) == expected
