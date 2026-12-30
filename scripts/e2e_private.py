"""Сквозная проверка приватного режима на настоящем testnet — без Telegram и без токена бота.

Что происходит:
  1. поднимается веб-сервер бота (zbot.web) на временной базе и порту 8091;
  2. «страница» — тот же web/app/scanner.js с собранным .wasm — запускается под Node.js в Docker
     с тестовым ключом просмотра из web/core/.local/ (ключ читает только она; здесь он нужен лишь затем,
     чтобы убедиться, что его нет ни в одном запросе);
  3. страница отдаёт боту адреса, бот выставляет счёт в приватном режиме;
  4. счёт оплачивается из тестового кошелька плательщика — так же, как в scripts/e2e_testnet.py;
  5. ждём, пока страница найдёт платёж в блоке, а сервер проверит его по блоку («замечен, k из N»);
  6. ждём, пока наблюдатель бота (тот же цикл, что в python -m zbot) дождётся MIN_CONFIRMATIONS
     подтверждений, перечитает блок и закроет счёт. Страница на этом шаге уже ни при чём.

Проверяется: до подтверждений счёт не оплачен и дохода нет; после — счёт оплачен, доход датирован
временем блока; ключ не появился ни в одном HTTP-запросе.

Подготовка (один раз): python web/core/scripts/export_local.py data/e2e-wallets/freelancer
                       bash web/core/build.sh wasm
Запуск с хоста (нужен Docker):  .venv/Scripts/python scripts/e2e_private.py [сумма в ₸]
"""

from __future__ import annotations

import asyncio
import collections
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aiohttp import web  # noqa: E402

from zbot.bot import App  # noqa: E402
from zbot.config import Config  # noqa: E402
from zbot.db import DB, iso  # noqa: E402
from zbot.ledger import FINAL, fmt_zec, report_csv  # noqa: E402
from zbot.rates import RateSource  # noqa: E402
from zbot.web import WebApi  # noqa: E402
from zbot.zcash.lwd import Lightwalletd, endpoint  # noqa: E402

PORT = 8091
UID = 1
KEY_FILE = ROOT / "web" / "core" / ".local" / "ufvk.txt"
PKG = ROOT / "web" / "core" / "pkg" / "zeelance_core_bg.wasm"
PAYER, PAYER_KEY = "/wallets/payer", "/wallets/payer.age"
PAGE_CONTAINER = "zeelance-e2e-page"
DEVTOOL = ["docker", "run", "--rm", "-i", "-v", f"{ROOT.as_posix()}/tools/bin:/opt/zd:ro",
           "-v", f"{ROOT.as_posix()}/wallets:/wallets", "rust:1-bookworm", "/opt/zd/zcash-devtool"]


class FakeBot:
    """Вместо Telegram: запоминает, что бот написал бы пользователю."""

    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str, **_: object) -> None:
        self.sent.append((chat_id, text))
        print(f"[bot -> user {chat_id}] {text.splitlines()[0]}")


async def sh(*args: str, answer: str | None = None) -> str:
    p = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.STDOUT)
    out, _ = await p.communicate(answer.encode() if answer else None)
    text = out.decode("utf-8", "replace")
    if p.returncode:
        raise SystemExit(f"command failed: {' '.join(args[-4:])}\n{text[-800:]}")
    return text


async def main() -> None:
    # консоль Windows: тексты бота с ₸ и значками; построчно — чтобы ход был виден и при выводе в файл
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    kzt = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    if not KEY_FILE.exists() or not PKG.exists():
        raise SystemExit("need web/core/.local/ufvk.txt (export_local.py) and web/core/pkg (build.sh wasm)")
    key = KEY_FILE.read_text(encoding="ascii").strip()  # не печатается

    tmp = tempfile.TemporaryDirectory(prefix="zeelance-e2e-", ignore_cleanup_errors=True)
    cfg = Config(bot_token="e2e-no-telegram", network="test", lightwalletd="zecrocks", devtool_cmd=[],
                 wallets_dir=Path(tmp.name), db_path=Path(tmp.name) / "e2e.sqlite", poll_seconds=20,
                 web_host="127.0.0.1", web_port=PORT, web_base_url=f"http://localhost:{PORT}",
                 web_app_dir=ROOT / "web" / "app", web_pkg_dir=ROOT / "web" / "core" / "pkg")
    bot = FakeBot()
    lwd = Lightwalletd(endpoint(cfg.lightwalletd, cfg.network))  # один на наблюдателя и на веб-сервер, как в боте
    app = App(cfg, DB(cfg.db_path), None, RateSource(), lwd)
    db = app.db
    api = WebApi(app, bot, lwd)

    # всё, что сервер получил по HTTP: строка запроса, заголовки, тело
    seen: list[tuple[str, str, str, bytes]] = []

    @web.middleware
    async def record(request: web.Request, handler):
        seen.append((request.method, request.raw_path, repr(sorted(request.headers.items())), await request.read()))
        return await handler(request)

    application = api.build()
    application.middlewares.insert(0, record)
    runner = web.AppRunner(application, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, cfg.web_host, PORT).start()
    token = app.issue_page_token(UID)  # то же, что делает команда /private
    print(f"web server on http://localhost:{PORT} (temp database), page token issued")
    # наблюдатель бота: он, а не страница, дожидается подтверждений и засчитывает платёж
    watcher = asyncio.create_task(app.watch_forever(bot))
    print(f"watcher started: a payment is final after {cfg.min_confirmations} confirmations, checked every {cfg.poll_seconds} s")

    page = await asyncio.create_subprocess_exec(
        "docker", "run", "--rm", "--name", PAGE_CONTAINER,
        "-e", f"ZL_TOKEN={token}", "-e", f"ZL_BASE=http://host.docker.internal:{PORT}",
        "-e", "ZL_KEY_FILE=/repo/web/core/.local/ufvk.txt", "-e", "ZL_INTERVAL_MS=10000",
        "-v", f"{ROOT.as_posix()}/web:/repo/web:ro", "-v", f"{ROOT.as_posix()}/scripts:/repo/scripts:ro",
        "-w", "/repo", "node:22-bookworm-slim", "node", "scripts/private_headless.mjs",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)

    leaked: list[str] = []

    async def page_log() -> None:
        last = ""
        async for raw in page.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if key in line:
                leaked.append("page output")
                continue
            shape = re.sub(r'"tip":\d+', "", line)  # состояние, отличающееся только высотой, — рутина
            if '"type":"progress"' in line or '"type":"idle"' in line or (shape == last and '"type":"state"' in line):
                continue  # рутину не печатаем
            last = shape
            print(f"[page] {line}")

    log_task = asyncio.create_task(page_log())
    try:
        await run(app, db, api, bot, kzt)
        check_requests(seen, key, token)
        assert not leaked, "the page printed the key"
        print("E2E PRIVATE OK")
    finally:
        if page.returncode is None:  # «страница» больше не нужна
            killer = await asyncio.create_subprocess_exec("docker", "kill", PAGE_CONTAINER,
                                                          stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await killer.wait()
        await page.wait()
        log_task.cancel()
        await asyncio.gather(log_task, return_exceptions=True)
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
        await runner.cleanup()
        await lwd.close()
        db.conn.close()
        tmp.cleanup()


async def run(app: App, db: DB, api: WebApi, bot: FakeBot, kzt: int) -> None:
    t0 = time.monotonic()
    while db.user(UID)["mode"] != "private" or db.pool_free(UID) < 30:  # страница отдала адреса
        if time.monotonic() - t0 > 120:
            raise SystemExit("E2E FAIL: the page did not supply addresses in 2 minutes")
        await asyncio.sleep(1)
    print(f"[{time.monotonic() - t0:4.0f}s] private mode on, free addresses: {db.pool_free(UID)}")

    inv = await app.create_invoice(UID, kzt, "e2e private")  # тот же путь, что у /invoice
    uri = app.invoice_view(inv, "en")[2]
    print(f"invoice {inv['number']}: {kzt} KZT = {fmt_zec(inv['amount_zat'])} ZEC @ {inv['rate_kzt']}, address from the page's pool")
    print(uri)

    await sh(*DEVTOOL, "wallet", "-w", PAYER, "sync")
    paid = await sh(*DEVTOOL, "wallet", "-w", PAYER, "pay", "-i", PAYER_KEY, "--payment-uri", uri, answer="y\n")
    last = [l for l in paid.strip().splitlines() if " INFO " not in l][-1]
    print("payer sent:", last)
    if "aborting" in paid.lower():
        raise SystemExit("E2E FAIL: the payer wallet did not send the payment")

    need = app.cfg.min_confirmations
    t1 = time.monotonic()

    # шаг «замечен»: страница нашла платёж в блоке, сервер сверил его с блоком и записал
    while not db.payments_for_invoice(inv["id"]):
        if time.monotonic() - t1 > 900:
            raise SystemExit("E2E TIMEOUT: payment not detected in 15 minutes")
        await asyncio.sleep(1)
    await asyncio.sleep(1)  # уведомление уходит сразу после записи платежа
    [pay] = db.payments_for_invoice(inv["id"])
    first = db.invoice(inv["id"])
    depth = await api.lwd.tip() - pay["height"] + 1
    if pay["final"]:  # страница нашла платёж уже глубоко в цепочке: шага ожидания нет
        print(f"[{time.monotonic() - t1:4.0f}s after payment] SEEN and already final: block {pay['height']}, "
              f"{depth} confirmations (needed {need})")
    else:
        print(f"[{time.monotonic() - t1:4.0f}s after payment] SEEN: tx={pay['txid']} in block {pay['height']}, "
              f"about {depth} of {need} confirmations; invoice status is {first['status']}, not paid yet")
        assert first["status"] not in FINAL and first["paid_zat"] == 0, dict(first)
        assert db.income(UID, "2000-01-01 00:00:00", "2100-01-01 00:00:00") == [], "income counted before it is final"
        if need > 1:
            assert any(f"{need}" in text and str(pay["height"]) in text and inv["number"] in text
                       for _, text in bot.sent), "no 'seen, k of N' notification"
        assert not any("оплачен" in text or " paid" in text for _, text in bot.sent), "paid was announced too early"

    # шаг «оплачен»: наблюдатель дождался подтверждений и перечитал блок
    t2 = time.monotonic()
    while db.invoice(inv["id"])["status"] not in FINAL:
        if not db.payments_for_invoice(inv["id"]):
            raise SystemExit("E2E FAIL: the payment dropped out of the chain before it was confirmed (see the bot messages above)")
        if time.monotonic() - t2 > 1200:
            raise SystemExit(f"E2E TIMEOUT: the payment did not get {need} confirmations in 20 minutes")
        await asyncio.sleep(2)
    inv = db.invoice(inv["id"])
    [pay] = db.payments_for_invoice(inv["id"])
    depth = await api.lwd.tip() - pay["height"] + 1
    print(f"[{time.monotonic() - t1:4.0f}s after payment] PAID: invoice {inv['number']} is {inv['status']}: "
          f"{fmt_zec(pay['zat'])} ZEC, tx={pay['txid']}, block {pay['height']}, {depth} confirmations (needed {need})")
    assert pay["final"] == 1 and depth >= need, (pay["final"], depth, need)

    # независимая сверка с блоком: транзакция в нём есть, дата дохода — время этого блока
    block = await api.lwd.block(pay["height"])
    block_time = iso(datetime.fromtimestamp(block.time, timezone.utc))
    assert pay["txid"] in block.txids, "txid is not in the block"
    assert inv["status"] == "paid" and inv["paid_zat"] == inv["amount_zat"] and not inv["late"], dict(inv)
    assert pay["block_time"] == block_time, (pay["block_time"], block_time)
    assert pay["rate_source"] == "block"
    [row] = db.income(UID, "2000-01-01 00:00:00", "2100-01-01 00:00:00")
    assert row["paid_at"] == block_time and report_csv([row]).splitlines()[1].startswith(block_time + ",")
    print(f"income dated by block time: {block_time} UTC (server noticed it at {pay['seen_at']} UTC), "
          f"rate {pay['rate_kzt']} KZT/ZEC [{pay['rate_source']}]")
    assert any("paid" in text or "оплачен" in text for _, text in bot.sent), "no paid notification"
    print("report row:", report_csv([row]).splitlines()[1])


def check_requests(seen: list[tuple[str, str, str, bytes]], key: str, token: str) -> None:
    """Ключ просмотра (и любой его заметный кусок) не появился ни в одном запросе; токен — только в заголовке."""
    marks = [key.encode(), key[:48].encode(), key[-48:].encode(), key[100:148].encode()]
    for method, path, headers, body in seen:
        blob = b" ".join((method.encode(), path.encode(), headers.encode(), body))
        assert not any(m in blob for m in marks), f"viewing key leaked in {method} {path.split('?')[0]}"
        assert token not in path, "page token appeared in a request line"
    counts = collections.Counter(f"{m} {p.split('?')[0]}" for m, p, _, _ in seen)
    print(f"server received {len(seen)} HTTP requests; the viewing key is in none of them:")
    for name, n in sorted(counts.items()):
        print(f"  {n:4d} x {name}")
    assert counts["POST /api/pool"] >= 1 and counts["POST /api/notes"] >= 1 and counts["GET /api/blocks"] >= 1


if __name__ == "__main__":
    asyncio.run(main())
