"""Export the local-only inputs of the real-testnet checks from a zcash-devtool wallet.

Reads the wallet's SQLite database read-only and writes two files into the output
directory (web/core/.local by default, which is git-ignored):

  ufvk.txt       the account's unified full viewing key. A SECRET: it reveals the whole
                 history of the wallet. This script never prints it.
  expected.json  what zcash-devtool itself recorded for that key: the Orchard-only
                 unified addresses it generated (with their diversifier indices) and
                 the shielded notes it found. Addresses and txids only, no keys.

Usage (host Python 3, no dependencies):
  python web/core/scripts/export_local.py data/e2e-wallets/freelancer [out_dir]
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

# zcash_client_sqlite `ReceiverFlags`: an address with exactly this value carries an
# Orchard receiver and nothing else, which is what `generate-address -p orchard` makes.
ORCHARD_ONLY = 0b1000
EXTERNAL_SCOPE = 0


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    wallet_dir = Path(sys.argv[1])
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / ".local"
    db_path = (wallet_dir / "data.sqlite").resolve()
    if not db_path.exists():
        raise SystemExit(f"no wallet database at {db_path}")

    # mode=ro: never write to the wallet, not even a journal file.
    conn = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)

    accounts = conn.execute("SELECT id, ufvk FROM accounts ORDER BY id").fetchall()
    if len(accounts) != 1 or not accounts[0][1]:
        raise SystemExit(f"expected exactly one account with a UFVK, found {len(accounts)}")
    account_id, ufvk = accounts[0]
    network = "test" if ufvk.startswith("uviewtest") else "main"

    addresses = [
        {"diversifier_index": str(int.from_bytes(index_be, "big")), "address": address}
        for index_be, address in conn.execute(
            "SELECT diversifier_index_be, address FROM addresses"
            " WHERE account_id = ? AND key_scope = ? AND receiver_flags = ?"
            " AND diversifier_index_be IS NOT NULL ORDER BY id",
            (account_id, EXTERNAL_SCOPE, ORCHARD_ONLY),
        )
    ]

    notes = []
    for pool, index_col in (("sapling", "output_index"), ("orchard", "action_index"), ("ironwood", "action_index")):
        rows = conn.execute(
            f"SELECT t.txid, t.mined_height, n.value, n.{index_col}, a.address, a.diversifier_index_be,"
            f"       a.receiver_flags, a.key_scope"
            f" FROM {pool}_received_notes n"
            f" JOIN transactions t ON t.id_tx = n.transaction_id"
            f" LEFT JOIN addresses a ON a.id = n.address_id"
            f" WHERE t.mined_height IS NOT NULL"
        )
        for txid, height, value, index, address, index_be, flags, key_scope in rows:
            notes.append(
                {
                    "txid": bytes(txid)[::-1].hex(),  # stored in protocol order; display order is reversed
                    "height": height,
                    "value": value,
                    "pool": pool,
                    "output_index": index,
                    "address": address if flags == ORCHARD_ONLY and key_scope == EXTERNAL_SCOPE else None,
                    "diversifier_index": str(int.from_bytes(index_be, "big")) if index_be is not None else None,
                }
            )
    notes.sort(key=lambda n: (n["height"], n["txid"], n["output_index"]))

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ufvk.txt").write_text(ufvk + "\n", encoding="ascii")
    (out_dir / "expected.json").write_text(
        json.dumps({"network": network, "addresses": addresses, "notes": notes}, indent=2) + "\n",
        encoding="ascii",
    )
    print(f"wrote {out_dir / 'ufvk.txt'} (viewing key, {len(ufvk)} chars, not shown)")
    print(f"wrote {out_dir / 'expected.json'}: network={network}, {len(addresses)} orchard-only addresses, {len(notes)} notes")
    for n in notes:
        print(f"  note: {n['pool']} height={n['height']} value={n['value']} txid={n['txid']}")


if __name__ == "__main__":
    main()
