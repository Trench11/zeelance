"""Сквозная проверка на настоящем testnet без Telegram.

Создаёт view-only кошелёк фрилансера, счёт, оплачивает его ZIP-321 ссылкой из кошелька
плательщика и ждёт, пока наблюдатель засчитает оплату.

Запуск (внутри образа, кошельки разработчика смонтированы в /wallets):
  docker run --rm -v ./wallets:/wallets -v ./data:/data --entrypoint python zcash-bot scripts/e2e_testnet.py [kzt]
"""

from __future__ import annotations

import asyncio
import re
import sys
import time
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zbot.db import DB, now_utc  # noqa: E402
from zbot.ledger import fmt_zec, zat_from_kzt  # noqa: E402
from zbot.rates import RateSource  # noqa: E402
from zbot.watcher import process  # noqa: E402
from zbot.zcash.devtool import Devtool  # noqa: E402
from zbot.zcash.zip321 import payment_uri  # noqa: E402

FREELANCER_FULL = "/wallets/shop"  # полный кошелёк фрилансера: из него берём только UFVK
PAYER, PAYER_KEY = "/wallets/payer", "/wallets/payer.age"
BIRTHDAY = 4748055


async def sh(*args: str, answer: str | None = None) -> str:
    p = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.STDOUT)
    out, _ = await p.communicate(answer.encode() if answer else None)
    text = out.decode()
    if p.returncode:
        raise SystemExit(f"command failed: {' '.join(args[:4])}\n{text[-800:]}")
    return text


async def main() -> None:
    kzt = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    dt = Devtool(["zcash-devtool"], Path("/data/e2e-wallets"))
    db = DB("/data/e2e.sqlite")
    wallet, uid = "freelancer", 1
    if not dt.wallet_path(wallet).exists():
        listing = await sh("zcash-devtool", "wallet", "-w", FREELANCER_FULL, "list-accounts")
        ufvk = re.search(r"UFVK:\s+(uviewtest1\S+)", listing).group(1)
        await dt.init_view_only(wallet, ufvk, "e2e-freelancer", birthday=BIRTHDAY)
        print("view-only wallet created (viewing key only, no spend key)")
    db.set_wallet(uid, wallet)

    rate = await RateSource().kzt_per_zec()
    zat = zat_from_kzt(kzt, rate)
    address = await dt.new_address(wallet)
    number = f"E2E-{int(time.time())}"
    now = now_utc()
    db.add_invoice(uid, number, "e2e test", kzt, rate, zat, address, now, now + timedelta(hours=1))
    uri = payment_uri(address, zat, memo=number, message=number)
    print(f"invoice {number}: {kzt} KZT = {fmt_zec(zat)} ZEC @ {rate}\n{uri}")

    t0 = time.monotonic()
    await sh("zcash-devtool", "wallet", "-w", PAYER, "sync")
    paid = await sh("zcash-devtool", "wallet", "-w", PAYER, "pay", "-i", PAYER_KEY, "--payment-uri", uri, answer="y\n")
    print("payer sent:", paid.strip().splitlines()[-1])
    if "aborting" in paid.lower():
        raise SystemExit("payer did not send the payment")

    while time.monotonic() - t0 < 600:
        await dt.sync(wallet)
        for ev in process(db, uid, await dt.transactions(wallet), rate, now_utc()):
            print(f"[{time.monotonic() - t0:5.0f}s] {ev.kind}: {fmt_zec(ev.zat)} ZEC tx={ev.txid[:16]}… height={ev.height} memo_ok={not ev.memo_mismatch}")
            if ev.kind in ("paid", "overpaid"):
                print("E2E OK")
                return
        await asyncio.sleep(10)
    raise SystemExit("E2E TIMEOUT: payment not detected in 10 minutes")


if __name__ == "__main__":
    asyncio.run(main())
