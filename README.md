![Zeelance](assets/logo-banner.png)

# Zeelance — private invoices & income records for freelancers in Telegram

> **Category:** I. Payments, Finance & Commerce · **Network:** Zcash **testnet** (TAZ, no real value) · **License:** MIT

A freelancer in Kazakhstan agrees on a job in a Telegram chat. With Zeelance they type `/invoice 15000 Logo for a cafe`, forward the invoice card (QR + ZIP-321 link) to the client, and the bot replies **“✅ Paid”** as soon as the shielded payment lands in a block. Every payment is recorded with its tenge value at the moment of receipt, so the freelancer gets a monthly income report for their accountant or tax return.

The bot holds **only a viewing key**. It can see incoming payments, but it cannot spend a single zatoshi — even if the bot server is compromised.

*Кратко по-русски:* Telegram-бот для фрилансеров. Счёт в тенге → QR/ссылка на оплату в Zcash → бот сам пишет «Оплачено» → отчёт о доходах в ₸ за месяц для бухгалтера или декларации. У бота только ключ просмотра: видит, но потратить не может.

---

## 1. Team

| Name | Role |
|---|---|
| Arsen | Product, testing, demo. Solo participant. |

Code was written with significant help from an AI assistant (Claude) — see [Existing work and AI assistance](#existing-work-and-ai-assistance).

## 2. Project Description

**Problem.** Freelancers settle deals in Telegram chats but get paid through bank transfers that expose their name, card and income to every client, or through public blockchains where anyone can trace every payment. On top of that, a self-employed person or sole proprietor (ИП) in Kazakhstan must report income **in tenge**, which means manually converting every crypto payment at the right rate.

**Who it is for.** Freelancers and small teams who work through Telegram: designers, developers, translators, tutors.

**How it works.**

1. `/connect <UFVK>` — the freelancer connects their wallet with a **viewing key** (exported from any Zcash wallet). The bot deletes that message from the chat and creates a *view-only* wallet.
2. `/invoice 15000 Logo for a cafe` — the bot fetches the ZEC/KZT rate, locks the ZEC amount, derives a **fresh shielded address for this invoice** and builds a ZIP-321 link with the invoice number in the encrypted memo. It sends a card with a QR code.
3. The freelancer forwards the card to the client, who pays from any Zcash wallet. The bot also gives a **client link** (`t.me/zlance_kz_bot?start=pay_<random token>`): the client opens the invoice in the bot in their own language and gets a ✅ **receipt** (or a “top up X ZEC” note) when the payment lands. The client sees only this invoice.
4. The watcher syncs every ~20 s. When a payment reaches the invoice's address it reports:
   - ✅ **paid** once the payment is in a block (with block height and txid; ⏳ “seen” first if the wallet reports it unmined),
   - ⚠️ **partially paid** (how much is missing; top-ups to the same address are counted),
   - ✅ **overpaid** (by how much),
   - ⌛ paid **after expiry**, ℹ️ **no/other memo** (still matched by the unique address),
   - 💰 a payment **without an invoice** to the main address.
5. `/report 2026-12` — CSV with date, invoice, ZEC amount, **rate and tenge value at receipt**, block height and txid, plus totals.
6. `/tax 2026-H2` — a **tax return draft**: income per month in tenge (at the rate at receipt) for a half-year or year, the total and a 4% tax estimate (Kazakhstan self-employed / simplified-regime IE, 2026 Tax Code), plus a CSV to copy into form 910.00 at cabinet.salyk.kz. It is a calculation, not a filed return.
7. `/accountant` — two ways to give an accountant access: the CSV, or the viewing key for **independent verification** in any Zcash wallet, without trusting the bot.

Other commands: `/invoices` (history and status), `/privacy` (who sees what), `/lang` (Russian / Kazakh / English — every message and the command menu, picked from the Telegram language on first start), `/help`.

## 3. Zcash Integration

**Why Zcash.** The product only makes sense with shielded payments and viewing keys: the client and the public see nothing, the bot sees only what it needs, and the freelancer chooses who else may look (an accountant). *“Private from everyone, transparent to whoever you choose.”*

| Zcash feature | How Zeelance uses it |
|---|---|
| Shielded transfers | All invoice addresses carry only a shielded receiver; amounts, parties and memos are encrypted on-chain. On testnet after NU8 the funds arrive in the **Ironwood** pool. |
| Unified full viewing key (UFVK) | The bot watches payments without spend authority. |
| Diversified addresses (“address per customer”) | A new address per invoice → payments are matched exactly, and clients can't link the freelancer's other invoices. |
| Encrypted memo | The invoice number (`INV-0001`) travels inside the payment. |
| ZIP-321 payment URIs | `zcash:<address>?amount=…&memo=<base64url>&message=…` in a QR and a copyable link. |
| Selective disclosure | The viewing key lets an accountant verify income independently. |

**Tools and services.** [zcash-devtool](https://github.com/zcash/zcash-devtool) (pinned commit `8e760fe`, built from source in Docker) on top of `librustzcash`; lightwalletd at `testnet.zec.rocks:443`; CoinGecko for the ZEC/KZT rate; Python 3.12 + aiogram 3; SQLite.

**What Zcash guarantees vs. what the app enforces.**

- *Zcash guarantees:* shielded payments hide sender, recipient, amount and memo on-chain; a viewing key cannot spend funds.
- *The app enforces:* invoice amounts, expiry, matching by address, partial/over-payment logic, the tenge conversion and the report. Zcash has no notion of an “invoice”.
- *Third parties:* the lightwalletd server (zec.rocks) serves blocks; CoinGecko provides the rate; Telegram carries the chat.

**Who sees what.**

| Party | Sees | Does not see |
|---|---|---|
| Public blockchain | That a shielded transaction happened | Amount, sender, recipient, memo |
| The bot (operator) | Incoming payments to the connected wallet (amount, memo, time), invoices, Telegram user id | Spend keys; cannot move funds |
| Telegram | The chat with the bot, including invoice cards | On-chain data beyond what's in the chat |
| zec.rocks (lightwalletd) | The bot's IP and sync timing | Which payments belong to the freelancer (compact-block scanning is local) |
| Client | This invoice's unique address | The freelancer's other invoices or balance |
| Accountant (if given the key) | All incoming history of that wallet | Spend keys |

The viewing key is **not stored in the bot's database**; it lives only in the view-only wallet files of zcash-devtool on the bot's disk.

## 4. Installation

- **Prerequisites:** Docker Desktop (or Docker Engine + Compose v2), ~2 GB free disk, internet. Tested on Windows 11 + Docker Desktop 29.
- **Dependencies:** everything is inside the image (Rust toolchain only in the build stage; Python packages from `requirements.txt`).
- **Steps:**

```bash
git clone <this repository>
cd <repository>
docker compose build        # first build compiles zcash-devtool from source: ~5–10 min
```

## 5. Running the Project

- **Configuration:** create a bot with [@BotFather](https://t.me/BotFather), then

```bash
cp .env.example .env
# edit .env and set BOT_TOKEN=<your token>. Never commit .env.
```

All other settings have working defaults (`ZCASH_NETWORK=test`, `LIGHTWALLETD=zecrocks`, `POLL_SECONDS=20`). `FIXED_RATE_KZT` can pin the rate if CoinGecko is unavailable.

- **Run:**

```bash
docker compose up -d
docker compose logs -f bot
```

Then open the bot in Telegram and send `/start`.

**You need a testnet wallet with a viewing key.** Any wallet that exports a testnet UFVK works. Without one, create a test wallet with the bundled zcash-devtool:

```bash
docker compose run --rm --entrypoint zcash-devtool bot wallet -w /data/demo-freelancer init --name demo -i /data/demo-freelancer.age -n test
docker compose run --rm --entrypoint zcash-devtool bot wallet -w /data/demo-freelancer list-accounts   # copy the UFVK (uviewtest1…)
```

Fund a payer wallet from the faucet at <https://faucet.testnet.valargroup.dev>.

## 6. Testing

**Automated tests** (no network, no funds needed):

```bash
docker compose run --rm --entrypoint python bot -m pytest -q
# or locally: python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q
```

Expected: `42 passed`. They cover:
- ZIP-321 link building and memo encoding (`INV-1` → `SU5WLTE`), memo length limits, no memo on transparent addresses;
- parsing real `zcash-devtool list-tx` output (fixture = a real testnet payment), Rust-escaped memos, change outputs, unmined transactions;
- invoice status: paid, partial → top-up → paid, overpaid, pending → mined, expired, late payment, missing memo, payment without an invoice, no duplicate notifications on repeated syncs;
- KZT ↔ zatoshi conversion (rounded up so the freelancer is never short), the income report and totals;
- parsing `/invoice` arguments (`15 000 Logo`, `300₸ fixes`, invalid input);
- the tax draft (income per month, total, 4% estimate), the client-link token → client chat, and that every text exists in RU/KK/EN with the same placeholders.

**Manual end-to-end check on testnet:**

1. `/connect <UFVK>` → “✅ Wallet connected in view-only mode”.
2. `/invoice 300 Test` → card with QR and `zcash:` link.
3. Pay the link from any testnet wallet, or from a devtool wallet:
   `zcash-devtool wallet -w <payer> pay -i <payer.age> --payment-uri "<link>"`.
4. Within ~1 minute: “⏳ seen” → “✅ INV-0001 paid … Block … Transaction …”.
5. Pay half of another invoice → “⚠️ partially paid … missing …”.
6. `/report` → CSV with the payments and their tenge value.

**Scripted end-to-end check** (needs two funded devtool testnet wallets in `./wallets`: `shop` = freelancer, `payer` = client):

```bash
docker run --rm -i -v ./wallets:/wallets -v ./data:/data --entrypoint python zcash-bot scripts/e2e_testnet.py 300
```

It creates a view-only wallet from the freelancer's UFVK, issues a 300 KZT invoice, pays the ZIP-321 link from the payer wallet and waits for the watcher. Result on Dec 20, 2026: `paid: 0.00096196 ZEC tx=47af71e7a4e4d705308e02626be95ea17ee995d73b30cd54f9a874ad1ce4bfd3 height=4765575 memo_ok=True` — detected **67 s** after sending.

A real payment used during development: txid `209436330dfd5cbb897bc662de4aa661528555b1012e40b5b79bc751d91691fe` (0.001 TAZ, memo `INV-1`), detected by a view-only wallet in ~30 s.

## 7. Project Limitations

**Incomplete features / planned:**
- Team payouts (split an invoice between team members), PDF receipts, payment reminders, a journal channel, paying by Zcash Name.
- `/connect` accepts a full viewing key (UFVK). An incoming-only key (UIVK) would reveal less (no outgoing history) but zcash-devtool's view-only import takes a UFVK.
- No per-period disclosure: a viewing key reveals the whole history of that wallet and cannot be revoked. We recommend a separate wallet/account for business income.
- The client receipt is a Telegram message with the txid, not a cryptographic payment disclosure (ZIP-311).
- The tax draft uses one rate (4%); the simplified-regime rate can be 2–6% depending on the region. It does not file anything.

**Known issues / assumptions:**
- **Testnet only.** Mainnet is intentionally disabled (`ZCASH_NETWORK=test`). The code is not audited.
- The bot depends on one lightwalletd server (zec.rocks) and CoinGecko. If the network is down the bot keeps retrying and tells the user; payments are not lost because the wallet catches up on the next sync. If the rate is unavailable no invoice is created.
- The rate is locked when the invoice is created; the income report uses the rate when the payment was **seen by the bot**, which may differ from the block time by up to the polling interval.
- `zcash-devtool` is a developer tool, not a stable API; we parse its text output (pinned commit + tests on real output).
- The bot operator can see the connected wallet's incoming payments. Self-hosting removes that trust.
- Telegram sees the chat. Invoice cards contain the amount and description.
- **Legal.** In Kazakhstan, using crypto-assets as a means of payment for goods and services is restricted (Law “On Digital Assets”, amendments in force since 2026). Prices in tenge are a conversion at the market rate, **not** a settlement in tenge. The tax hints are informational, not tax advice. This is a hackathon prototype for jurisdictions where such payments are permitted.

## Existing work and AI assistance

- **Before Build Weekend (Dec 15–18):** research, a technical spike proving that a view-only wallet sees a shielded testnet payment with memo, building zcash-devtool in Docker, and the project skeleton (ZIP-321 builder, `list-tx` parser, tests).
- **During Build Weekend:** the bot, invoices, watcher, income report, accountant flow, README.
- **Reused:** zcash-devtool (MIT/Apache-2.0) and its dependencies (librustzcash), aiogram (MIT), qrcode (BSD), httpx (BSD), python-dotenv (BSD).
- **AI assistance:** most of the code and documentation was written with Claude (Anthropic) under the participant's direction; the participant defined the product, made the decisions and tested the flows.

## Submitted version and demo

- Repository: this GitHub repository.
- Submitted version: the full commit hash given in the submission form.
- Demo video: posted in the Zcash Build Weekend Telegram Submissions topic.
