![Zeelance](assets/logo-banner.png)

# Zeelance — private invoices & income records for freelancers in Telegram

> **Category:** I. Payments, Finance & Commerce · **Network:** Zcash **testnet** (TAZ, no real value) · **License:** MIT

> **Status.** This README describes the code as it is now. The version submitted to Zcash Build Weekend is commit `f912a80`. What changed after it, and why, is listed in [After the hackathon](#after-the-hackathon). What has not been checked yet is listed in [Not verified yet](#not-verified-yet).

A freelancer in Kazakhstan agrees on a job in a Telegram chat. With Zeelance they type `/invoice 15000 Logo for a cafe`, forward the invoice card (QR + ZIP-321 link) to the client, and the bot replies **“✅ Paid”** once the shielded payment is in a block and that block has enough confirmations (3 by default). Every payment is recorded with its tenge value at the time of its block, so the freelancer gets a monthly income report for their accountant or tax return.

The bot holds **only a viewing key**. It can see incoming payments, but it cannot spend a single zatoshi — even if the bot server is compromised. In private mode, added after the hackathon, the bot does not get the key at all: it stays in the freelancer's browser. See [Two modes](#two-modes).

*Кратко по-русски:* Telegram-бот для фрилансеров. Счёт в тенге → QR/ссылка на оплату в Zcash → бот сам пишет «Оплачено» → отчёт о доходах в ₸ за месяц для бухгалтера или декларации. У бота только ключ просмотра: видит, но потратить не может. В приватном режиме (/private) ключ остаётся в браузере фрилансера.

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

1. `/connect <UFVK>` — the freelancer connects their wallet with a **viewing key** (exported from any Zcash wallet). The bot tries to delete that message from the chat, says whether it could, and creates a *view-only* wallet on the server. The other way to connect is `/private`, where the key is never sent to the bot (see [Two modes](#two-modes)).
2. `/invoice 15000 Logo for a cafe` — the bot fetches the ZEC/KZT rate, locks the ZEC amount, derives a **fresh shielded address for this invoice** and builds a ZIP-321 link with the invoice number in the encrypted memo. It sends a card with a QR code.
3. The freelancer forwards the card to the client, who pays from any Zcash wallet. The bot also gives a **client link** (`t.me/zeelance_bot?start=pay_<random token>`): the client opens the invoice in the bot in their own language and gets a ✅ **receipt** (or a “top up X ZEC” note) when the payment is counted. The client sees only this invoice.
4. The watcher syncs every ~20 s. When a payment reaches the invoice's address it reports:
   - ⏳ **seen**: first “seen on the network” if the wallet reports it unmined, then “in block …, confirmations: 1 of 3”,
   - ✅ **paid** once the payment's block has `MIN_CONFIRMATIONS` confirmations (with block height and txid; see [Confirmations](#confirmations)),
   - ⚠️ **partially paid** (how much is missing; top-ups to the same address are counted),
   - ✅ **overpaid** (by how much),
   - ⌛ paid **after expiry**, ℹ️ **no/other memo** (still matched by the unique address),
   - 💰 a payment **without an invoice** to the main address.
5. `/report 2026-12` — CSV with date (block time), invoice, ZEC amount, **rate and tenge value at receipt**, block height and txid, plus totals.
6. `/tax 2026-H2` — a **tax return draft**: income per month in tenge (at the rate at receipt) for a half-year or year, the total and a 4% tax estimate (Kazakhstan self-employed / simplified-regime IE, 2026 Tax Code), plus a CSV to copy into form 910.00 at cabinet.salyk.kz. It is a calculation, not a filed return.
7. `/accountant` — two ways to give an accountant access: the CSV, or the viewing key for **independent verification** in any Zcash wallet, without trusting the bot.

Other commands: `/private` (private mode), `/disconnect` (remove the key from the server), `/invoices` (history and status), `/privacy` (who sees what), `/lang` (Russian / Kazakh / English — every message and the command menu, picked from the Telegram language on first start), `/help`.

### Two modes

There are two ways to connect a wallet. Both use the same kind of key, a unified full viewing key (UFVK). The difference is where the key is kept.

| | Regular mode (`/connect`) | Private mode (`/private`) |
|---|---|---|
| Where the viewing key is | On the operator's server, in plain text, inside a view-only zcash-devtool wallet | In the freelancer's browser (`localStorage`). The server never receives it |
| Who notices payments | The server, every `POLL_SECONDS` (20 s), whether or not the freelancer is online | A web page in the freelancer's browser, every 30 s, **only while the page is open** |
| Invoice addresses | Generated by the server wallet | Derived from the key in the browser and handed to the bot in advance; the page keeps up to 30 unused ones there |
| Invoice number in the memo | Read and compared | Not available: the page reads compact blocks, which carry no memo. The invoice is matched by its address |
| Payment to the wallet without an invoice | Reported (💰) | Stays on the device. The bot is told only about payments to invoice addresses |
| How to turn it off | `/disconnect` | “Forget key on this device” on the page |

`/start` and `/help` list `/private` first and describe `/connect` as the mode where the key is stored on the operator's server.

**Starting private mode.**

1. Send `/private`. The bot replies with a personal link to the page: `WEB_BASE_URL/#t=<token>`. The token sits in the URL fragment, which the browser does not send when it loads the page. The bot's database keeps only the SHA-256 hash of the token.
2. Open the link in a browser and paste the viewing key. The page checks the key in a WebAssembly module (`web/core`, built from the same Zcash crates as zcash-devtool) and saves it in that browser's `localStorage`.
3. The page derives invoice addresses from the key and sends them to the bot. The bot writes “✅ Private mode is on” in Telegram. From this moment the server wallet no longer watches payments for this user.
4. `/invoice` works as before. The bot takes the next address from those the page supplied. If none are left, it asks to open the page.
5. While the page is open it downloads new compact blocks (the bot relays them from lightwalletd), tries to decrypt them with the key inside the browser, and reports payments to invoice addresses: transaction id, block height, amount, address.
6. For each reported payment the bot reads that block from lightwalletd itself, checks that the transaction id is in it and takes the block time from it. Then the bot counts confirmations on its own. The page does not have to stay open for that step.

**Payments are noticed only while the page is open.** If the page was closed when the client paid, open it again: it continues from the last block it scanned. A page with no saved position (another browser, cleared site data) starts from the block before the oldest open invoice; the bot tells it that height. Invoices that expired more than 3 days ago are not taken into account, and the start is never more than 20,000 blocks back. The page works in one tab at a time.

**Switching and going back.**

- Regular → private: send `/private` and connect the page with the same key. Invoices that are still open are then found by the page. The key sent earlier with `/connect` **stays on the server** until `/disconnect`; the bot says so in its reply.
- Private → regular: send `/connect` if the key is still on the server, otherwise `/connect <UFVK>`. The page link stops working.
- `/private` again, at any time, gives a new link. The old link stops working at once.
- Remove the key from the browser: “Forget key on this device” on the page. It removes the key, the link and the scan position from that browser. Invoices and income records in the bot stay; `/disconnect all` removes those.

## 3. Zcash Integration

**Why Zcash.** The product only makes sense with shielded payments and viewing keys: the client and the public see nothing, the bot sees only what it needs, and the freelancer chooses who else may look (an accountant). *“Private from everyone, transparent to whoever you choose.”*

| Zcash feature | How Zeelance uses it |
|---|---|
| Shielded transfers | All invoice addresses carry only a shielded receiver; amounts, parties and memos are encrypted on-chain. On testnet after NU8 the funds arrive in the **Ironwood** pool. |
| Unified full viewing key (UFVK) | Payments are watched without spend authority: by the server wallet in regular mode, by the page in the browser in private mode. |
| Diversified addresses (“address per customer”) | A new address per invoice → payments are matched exactly, and clients can't link the freelancer's other invoices. |
| Encrypted memo | The invoice number (`INV-0001`) travels inside the payment. Read in regular mode only. |
| ZIP-321 payment URIs | `zcash:<address>?amount=…&memo=<base64url>&message=…` in a QR and a copyable link. |
| Compact blocks and trial decryption | Private mode: the page scans compact blocks in the browser with the viewing key. |
| Selective disclosure | The viewing key lets an accountant verify income independently. |

**Tools and services.** [zcash-devtool](https://github.com/zcash/zcash-devtool) (pinned commit `8e760fe`, built from source in Docker with two small patches from `patches/`) on top of `librustzcash`; a Rust crate compiled to WebAssembly for the private-mode page (`web/core`, same pinned crates, see [web/core/README.md](web/core/README.md)); lightwalletd at `testnet.zec.rocks:443`; CoinGecko for the ZEC/KZT rate; Python 3.12 + aiogram 3 + aiohttp (page server inside the bot process); SQLite.

**What Zcash guarantees vs. what the app enforces.**

- *Zcash guarantees:* shielded payments hide sender, recipient, amount and memo on-chain; a viewing key cannot spend funds.
- *The app enforces:* invoice amounts, expiry, matching by address, partial/over-payment logic, the number of confirmations, the tenge conversion and the report. Zcash has no notion of an “invoice”.
- *Third parties:* the lightwalletd server (zec.rocks) serves blocks; CoinGecko provides the rate; Telegram carries the chat.

### Who sees what

| Party | Regular mode (`/connect`) | Private mode (`/private`) |
|---|---|---|
| Public blockchain | That a shielded transaction happened. Not the amount, sender, recipient or memo. | Same. |
| Operator's server (bot process, database, wallet files, backups, anyone who breaks in) | **Stores the viewing key in plain text** in the zcash-devtool wallet directory (not in the bot's own database). A full viewing key shows the whole history of that wallet account: incoming and outgoing payments, amounts, memos, past and future. It cannot be revoked. The bot itself reads only incoming payments. Also sees invoices and the Telegram user ids of the freelancer and of clients who opened a client link. Cannot spend. | **Has no key.** Sees invoices (amount, description, address), the addresses the page supplied for future invoices, and for each payment the page reports: transaction id, block height, amount, address. Sees Telegram user ids, the IP address the page connects from and when the page is open (requests are not logged, but they arrive). Does not see other wallet activity, the balance, outgoing payments or memos. Cannot spend. |
| Telegram | The whole chat with the bot: invoice cards (amount, description, address), payment notices (amount, transaction id), CSV reports. **Also the `/connect` message with the viewing key.** The bot tries to delete it from the chat and says whether it could. Deleting it from the chat tells us nothing about what Telegram keeps. | The same chat, without a key. Sees the page link. The link opens the page API (see [limits](#limits-of-private-mode)); it does not contain the key. If the link is opened in Telegram's in-app browser, the page and the pasted key are inside the Telegram app. We have not tested that and make no claim about what the app can read there. Open the link in an ordinary browser. |
| lightwalletd server (zec.rocks) | The bot's IP address and when it syncs. The ids of the wallet's transactions: the bot downloads each one in full (`enhance`) to read the memo, so the server can tell which shielded transactions belong to wallets watched from this IP. Not amounts, addresses or memos. Not the wallet's transparent addresses (devtool is built without that feature, see [below](#the-key-in-regular-mode)). Can withhold blocks or serve false ones. | The bot's IP address, not the freelancer's: the page talks only to the bot. The block ranges that pages ask for through the bot's relay, and the heights of the blocks the bot re-reads to check a reported payment. So it can tell that a block matters to some user of this bot, not which transaction in it. Can withhold blocks or serve false ones. |
| Whoever serves the page code | Not used. | Today this is the operator's server: the bot process serves `web/app` and the WebAssembly module. The code that handles the key is downloaded on every visit, so whoever serves it **can serve a version that sends the key away**. That means the operator, an intruder on the server, or a proxy that terminates TLS. The content-security policy that limits the page to its own origin is sent by the same server. |
| Tunnel or HTTPS proxy in front of the server | Not used. | None is configured today: the page listens on localhost only. If one is added and it terminates TLS, it sees the page token, invoices, reported payments and the visitor's IP address. It can alter the page code, so it has the same power over the key as the operator. It can also make the bot record a payment that did not happen, because it holds the token. A proxy that only forwards encrypted traffic sees IP addresses and timing. |
| Freelancer's browser and device | Nothing. | The viewing key in plain text in `localStorage`, plus the page token and the scan position. Readable by browser extensions with access to the site, by malware, and by anyone with the unlocked device. |
| Client (payer) | The address, amount and description of this invoice. Not the freelancer's other invoices or balance. The receipt is a Telegram message from the bot. | Same. The receipt rests on what the freelancer's page reported (see [limits](#limits-of-private-mode)). |
| Accountant (if given the key) | All history of that wallet account. Cannot spend. | Same. |
| CoinGecko | The bot's IP address and when it asks for the ZEC/KZT rate. For a payment found more than an hour after its block: a request for the rate history around that block's time. | Same. |

Nobody in this table can spend the freelancer's funds: a viewing key has no spend authority.

### Limits of private mode

- **The page code comes from the operator.** The key stays in the browser as long as the page runs the code from this repository. The server, or anything that terminates TLS in front of it, can serve different code to one user and take the key. So private mode protects against an operator who is curious but honest, and against a leak of the server's disk or database. It does not protect against an operator who is dishonest or has been hacked. There are no published file hashes and no separate static host yet. A viewing key that was taken shows the whole history of that wallet account and cannot be revoked, so use a separate account for business income.
- **The bot checks part of a payment report, not all of it.**
  - It checks, over its own lightwalletd connection, that the transaction id is in the block at the stated height and that the height is not above the chain tip.
  - It takes the block time from that block, not from the page.
  - It waits for `MIN_CONFIRMATIONS` and re-reads the block before the payment counts (see [Confirmations](#confirmations)).
  - It takes **the amount and the recipient address on the page's word**. They are encrypted on-chain and only the key holder can read them.

  So in private mode a “paid” notice, an income row and the client's receipt are statements by the freelancer's own page, checked only as far as the list above goes. A freelancer with a modified page, or anyone who holds the page link, can make the bot record a payment that did not happen by naming any real transaction in a real block. The viewing key remains the way for an accountant to verify income independently. A check that would bind the amount and the recipient (opening the note on the bot side) is not implemented.
- **The page link is a bearer token.** Whoever has the link can use the page API as that user: read the invoices (number, address, amount, description), add invoice addresses and report payments. Adding addresses matters: a later invoice could then carry an address that belongs to someone else. The bot sends a Telegram message every time addresses are added. The link has no expiry. `/private` issues a new link: the old one stops working at once and the supplied addresses that were not used yet are dropped. Addresses already given to invoices stay. The page does not check that the invoice addresses shown by the bot derive from its own key. The link does not contain the viewing key, and the server has no key to give out.
- **The key is not encrypted in the browser.** See the browser row in the table.
- **Payments are noticed only while the page is open.** See [Two modes](#two-modes).
- **No memo.** The invoice number in the memo is not checked in private mode. The invoice is found by its address.
- **The block source is trusted.** Like any light wallet, both modes rely on the lightwalletd server for true blocks. In private mode the blocks reach the page through the bot's relay. Compact-block decryption checks no proofs, so the lightwalletd server, the bot host or a TLS-terminating proxy could make the page report a payment that is not real, to an address they know. Details: [web/core/README.md](web/core/README.md), “What a scan result proves”.
- **The block relay is open and rate limited.** `/api/blocks` and `/api/tip` serve public chain data and need no token. They share one global request budget. When it is used up the server answers 429 and the page retries on a later pass. Requests with a token have a per-user budget.

### Confirmations

A payment counts when its block has `MIN_CONFIRMATIONS` confirmations. A block at the chain tip has 1. The default is 3; it is set in `.env` and accepts 1 to 1000.

Three is a product choice for small testnet invoices. ZIP 315 (a draft) recommends 10 confirmations for payments received from other people; 3 is its figure for a wallet's own outputs. Set `MIN_CONFIRMATIONS=10` to follow it. `MIN_CONFIRMATIONS=1` gives the behaviour of the submitted version: paid as soon as the payment is in a block.

What the freelancer sees for one payment:

1. Regular mode only, if the wallet reports the transaction before it is mined: “⏳ INV-0001: payment of X ZEC seen on the network, waiting for a block…”
2. “⏳ INV-0001: payment of X ZEC is in block H. Confirmations: 1 of 3. I will tell you when it is confirmed.” Sent once per payment, and once more if the payment drops out and gets into another block.
3. “✅ INV-0001 paid … Block … Transaction …” when the block is deep enough. Only at this step does the invoice become paid, partially paid or overpaid, the payment enter `/report` and `/tax`, and the client get a receipt.
4. If the block was replaced before step 3: “⚠️ … the payment dropped out of the chain … The payment is not counted.” If the transaction expired without getting into a block, there is a separate message.

Between steps 2 and 3 the invoice shows ⏳ in `/invoices`, and the private-mode page shows “confirming, k of N”. The target block interval is 75 seconds, so three confirmations take a few minutes.

The bot counts confirmations, not the page. In regular mode the unconfirmed record follows what the server wallet shows on every sync. In private mode the watcher re-reads the block at the recorded height from lightwalletd: if the transaction id is still there and the block is deep enough, the payment counts; if it is gone on two passes in a row, the record is removed and the freelancer is told. One such answer is not enough: a lagging node behind the lightwalletd address would otherwise take back a real payment. If the bot loses a record that the page still sees in the chain, the page reports the payment again (three times at most).

Limits: a payment that has been counted is never taken back, so a chain reorganisation deeper than `MIN_CONFIRMATIONS` is not handled. If the lightwalletd server does not answer with the chain tip, payments are recorded but nothing is counted in that pass.

### The key in regular mode

- **In the chat.** `/connect` works only in a private chat with the bot; elsewhere the bot refuses. The bot tries to delete every `/connect` message that carries arguments before it does anything else. The reply starts with “The message with your key was deleted from the chat” or with “I could not delete your message with the key. Delete it yourself … Treat this key as seen by Telegram.” A viewing key, a spending key or a 12/24-word phrase sent as a plain message (or put into an edited message) is handled the same way: the bot tries to delete it, does not use it and explains what to do.
- **On the way to zcash-devtool.** The key is passed on **stdin**, not on the command line. Upstream `init-fvk` takes the key only as the `--fvk` argument, which is visible in the process list (`ps`, `docker top`) while the command runs. `patches/devtool-init-fvk-stdin.patch` makes the argument optional and reads one line from stdin instead. The Dockerfile applies the patch. `zbot/zcash/devtool.py` has no argument fallback and cuts the key out of error text.
- **On disk.** zcash-devtool keeps the key in plain text in the wallet database under `WALLETS_DIR` (`./data/wallets` on the host). The bot's own database does not contain it. Whoever can read that directory or a backup of it has the key.
- **Transparent addresses.** With default features, devtool's `sync` and `enhance` ask the lightwalletd server about the wallet's transparent addresses. The image builds devtool with `--no-default-features`, and `patches/devtool-enhance-no-taddr.patch` skips the remaining requests in `enhance`. The bot needs shielded addresses only.

**Removing the key: `/disconnect`.**

- `/disconnect` deletes the wallet directory with the key from the server, then clears the wallet reference in the database. Invoices and income records stay. In regular mode the unpaid invoices are closed (they show as expired), because nothing watches them any more; the reply says how many. For a private-mode user who still had an old key on the server, the page link and the invoice addresses are kept and the page keeps working.
- `/disconnect all` also deletes the invoices, the payments, the addresses supplied by the page and the user record (language, mode, hash of the page link). The reply gives the counts.
- If the directory cannot be deleted, the bot says so and changes nothing in the database.
- The reply lists what the bot cannot remove: the chat history on Telegram's servers, the operator's backups and traces on the server disk until they are overwritten (this is an ordinary file delete, not a secure wipe), and the key in the browser.
- A viewing key that was already copied cannot be revoked. `/disconnect` stops this server from using the key. It does not undo earlier exposure.

## 4. Installation

- **Prerequisites:** Docker Desktop (or Docker Engine + Compose v2), ~2 GB free disk, internet. Tested on Windows 11 + Docker Desktop 29.
- **Dependencies:** everything is inside the image (Rust toolchain only in the build stages; Python packages from `requirements.txt`).
- **Steps:**

```bash
git clone <this repository>
cd <repository>
docker compose build        # first build compiles zcash-devtool (~5–10 min) and the WebAssembly module from source
```

The build has three stages: zcash-devtool with the patches from `patches/`, the WebAssembly module from `web/core`, and the Python bot with the page from `web/app`.

## 5. Running the Project

- **Configuration:** create a bot with [@BotFather](https://t.me/BotFather), then

```bash
cp .env.example .env
# edit .env and set BOT_TOKEN=<your token>. Never commit .env.
```

All other settings have working defaults (`ZCASH_NETWORK=test`, `LIGHTWALLETD=zecrocks`, `POLL_SECONDS=20`, `MIN_CONFIRMATIONS=3`, `WEB_BASE_URL=http://localhost:8080`). `FIXED_RATE_KZT` can pin the rate if CoinGecko is unavailable.

- **Run:**

```bash
docker compose up -d
docker compose logs -f bot
```

Then open the bot in Telegram and send `/start`.

**The private-mode page.** The bot process also serves the page on port 8080. Compose publishes it on `127.0.0.1:8080` only, and `WEB_BASE_URL` is the address the bot puts into the `/private` link. With the defaults the link works only in a browser on the machine that runs the bot. To open it from another device, put your own HTTPS reverse proxy or tunnel in front of port 8080 and set `WEB_BASE_URL` to its address. That setup is not configured and not tested here; read the tunnel row in [Who sees what](#who-sees-what) first. The browser stores the key per site address, so a changed address means the key has to be pasted again.

**You need a testnet wallet with a viewing key.** Any wallet that exports a testnet UFVK works. Without one, create a test wallet with the bundled zcash-devtool:

```bash
docker compose run --rm --entrypoint zcash-devtool bot wallet -w /data/demo-freelancer init --name demo -i /data/demo-freelancer.age -n test
docker compose run --rm --entrypoint zcash-devtool bot wallet -w /data/demo-freelancer list-accounts   # copy the UFVK (uviewtest1…)
```

Fund a payer wallet from the faucet at <https://faucet.testnet.valargroup.dev>.

## 6. Testing

**Automated tests of the bot** (no network, no funds needed):

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q
# Windows: .venv/Scripts/python instead of .venv/bin/python
```

Expected: `141 passed` (`140 passed, 1 skipped` if `web/core/pkg` is not built). The same inside Docker:

```bash
docker compose run --rm --no-deps --entrypoint python bot -m pytest -q
```

They cover:
- ZIP-321 link building and memo encoding (`INV-1` → `SU5WLTE`), memo length limits, no memo on transparent addresses;
- parsing real `zcash-devtool list-tx` output (fixture = a real testnet payment), Rust-escaped memos, change outputs, unmined transactions;
- invoice status: paid, partial → top-up → paid, overpaid, pending → mined, expired, late payment, missing memo, payment without an invoice, no duplicate notifications on repeated syncs;
- KZT ↔ zatoshi conversion (rounded up so the freelancer is never short), the income report and totals;
- parsing `/invoice` arguments (`15 000 Logo`, `300₸ fixes`, invalid input);
- the tax draft (income per month, total, 4% estimate), the client-link token → client chat, and that every text exists in RU/KK/EN with the same placeholders;
- block time: income dated by the block, the rate at block time, the `rate_basis` column;
- regular mode key handling, with a fake devtool that records its arguments and stdin: the key arrives on stdin and never in the arguments, the deletion message is honest, two `/connect` at once leave one wallet, `/disconnect` and `/disconnect all`;
- the page API on real testnet compact blocks from `web/core/fixtures`: token checks, the address pool, a reported payment checked against its block, forged and foreign reports, security headers, rate limits;
- confirmations: “seen” once, paid exactly once at depth N, a payment that left the chain before that is removed, the private-mode re-check without the page, `scan_from`.

**Tests of the page logic** (Node.js in Docker; they run `web/app/scanner.js` against a fake bot):

```bash
MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W 2>/dev/null || pwd)/web:/repo/web:ro" -v "$(pwd -W 2>/dev/null || pwd)/scripts:/repo/scripts:ro" -w /repo node:22-bookworm-slim node --test scripts/test_scanner.mjs
```

Expected: `pass 28`, `fail 0`. Two of the tests use the real WebAssembly module with a local test wallet (`web/core/.local`, see [web/core/README.md](web/core/README.md)); without it they are skipped: `pass 26`, `skipped 2`.

**Checks of the WebAssembly module** against real testnet payments: see [web/core/README.md](web/core/README.md) (`bash web/core/build.sh test`, `wasm`, `node`). They need a local test wallet and Docker.

**Manual end-to-end check on testnet (regular mode):**

1. `/connect <UFVK>` → “✅ Wallet connected in view-only mode”.
2. `/invoice 300 Test` → card with QR and `zcash:` link.
3. Pay the link from any testnet wallet, or from a devtool wallet:
   `zcash-devtool wallet -w <payer> pay -i <payer.age> --payment-uri "<link>"`.
4. Within ~1 minute: “⏳ … in block …, confirmations: 1 of 3”. A few minutes later: “✅ INV-0001 paid … Block … Transaction …”.
5. Pay half of another invoice → “⚠️ partially paid … missing …”.
6. `/report` → CSV with the payments and their tenge value.
7. `/disconnect` → “The wallet with the viewing key was removed from the server”.

**Manual check of private mode:** `/private` → open the link in a browser on the bot's machine → paste the UFVK → “✅ Private mode is on” in Telegram → `/invoice 300 Test` → pay → the page shows “confirming, 1 of 3”, then the bot writes “✅ paid”.

**Scripted end-to-end check, regular mode** (needs two funded devtool testnet wallets in `./wallets`: `shop` = freelancer, `payer` = client):

```bash
docker run --rm -i -v ./wallets:/wallets -v ./data:/data -v ./scripts:/app/scripts:ro --entrypoint python zcash-bot scripts/e2e_testnet.py 300
```

It creates a view-only wallet from the freelancer's UFVK, issues a 300 KZT invoice, pays the ZIP-321 link from the payer wallet and waits for the watcher. Result on Dec 20, 2026, with the submitted version (paid at one confirmation): `paid: 0.00096196 ZEC tx=47af71e7a4e4d705308e02626be95ea17ee995d73b30cd54f9a874ad1ce4bfd3 height=4765575 memo_ok=True` — detected **67 s** after sending.

**Scripted end-to-end check, private mode:** `scripts/e2e_private.py` (run from the host, see the header of the file). It starts the page server on a temporary database, runs the same `scanner.js` with the built WebAssembly module under Node.js, pays an invoice from the payer wallet and waits for the “seen” step and then for the watcher to count the payment after `MIN_CONFIRMATIONS`. It also checks that the viewing key appears in no HTTP request. Result on Dec 30, 2026 (testnet, `MIN_CONFIRMATIONS=3`): invoice of 300 KZT = 0.00070754 ZEC, `tx=3c3f6054671c465189ab0fe24f43cf4155b2a8fca6e3ba7e1d4f73075389f856`, block 4804330; “seen, 1 of 3” **18 s** after sending, “paid” after **98 s** at 3 confirmations; income dated by the block time; 29 HTTP requests, the key in none of them.

A real payment used during development: txid `209436330dfd5cbb897bc662de4aa661528555b1012e40b5b79bc751d91691fe` (0.001 TAZ, memo `INV-1`), detected by a view-only wallet in ~30 s.

## 7. Project Limitations

**Incomplete features / planned:**
- Team payouts (split an invoice between team members), PDF receipts, payment reminders, a journal channel, paying by Zcash Name.
- Both modes take a full viewing key (UFVK). An incoming-only key (UIVK) would reveal less (no outgoing history) but zcash-devtool's view-only import takes a UFVK.
- No per-period disclosure: a viewing key reveals the whole history of that wallet and cannot be revoked. We recommend a separate wallet/account for business income.
- The client receipt is a Telegram message with the txid, not a cryptographic payment disclosure (ZIP-311).
- The tax draft uses one rate (4%); the simplified-regime rate can be 2–6% depending on the region. It does not file anything.
- Private mode: no check of the amount and recipient on the bot side, no published hashes of the page files, no separate host for the page, no expiry of the page link. See [Limits of private mode](#limits-of-private-mode).

**Known issues / assumptions:**
- **Testnet only.** Mainnet is intentionally disabled (`ZCASH_NETWORK=test`). The code is not audited.
- The bot depends on one lightwalletd server (zec.rocks) and CoinGecko. If the network is down the bot keeps retrying and tells the user. In regular mode payments are not lost because the wallet catches up on the next sync; in private mode the page catches up the next time it is open. If the rate is unavailable no invoice is created.
- The rate is locked when the invoice is created. The income report dates each payment by its **block time** and uses the rate at that time: the current rate if the block is less than an hour old, otherwise the nearest point of CoinGecko's history. If the history is unavailable, the current rate is used and the row is marked `detection` in the `rate_basis` column of the CSV.
- `zcash-devtool` is a developer tool, not a stable API; we parse its text output (pinned commit + tests on real output).
- In regular mode the operator's server holds the viewing key and can see that wallet's history. Private mode moves the key to the browser, with the limits listed above. Self-hosting the bot removes the operator from both.
- Telegram sees the chat. Invoice cards contain the amount, the description and the address; payment notices contain the amount and the transaction id.
- A counted payment is never taken back (see [Confirmations](#confirmations)).
- **Legal.** In Kazakhstan, using crypto-assets as a means of payment for goods and services is restricted (Law “On Digital Assets”, amendments in force since 2026). Prices in tenge are a conversion at the market rate, **not** a settlement in tenge. The tax hints are informational, not tax advice. This is a hackathon prototype for jurisdictions where such payments are permitted.

### Not verified yet

- **Phones and the Telegram in-app browser.** The page was not opened on a phone or inside Telegram. Whether WebAssembly, the worker and `localStorage` behave there is unknown.
- **Browsers other than desktop Chromium.** On Dec 30, 2026 the page was opened in desktop Chromium at phone width against the real page server on testnet: a real viewing key was accepted, 30 addresses went to the bot, the blocks were scanned to the tip and two invoices were listed. Safari and Firefox were not tried. No payment was watched to the end in a browser; that was done only by the scripted check under Node.js.
- **Mainnet.** The bot refuses to start with anything but `ZCASH_NETWORK=test`.
- **Access from outside.** No public address is configured. The page has been served on localhost only; no tunnel or reverse proxy was tried, and the HTTPS-only header (HSTS) is covered by a unit test only.
- **The new regular-mode flow through real Telegram.** `/connect` with the key on stdin, `/disconnect` and the message deletion are tested with a fake devtool and a recorded Telegram session. The patched devtool binary was built and run on its own.
- **A real chain reorganisation.** Taking back an unconfirmed payment is tested with simulated blocks only.
- **Sapling and Orchard-pool receipts.** Both real payments in the fixtures are Ironwood notes. The page API rejects reports for the Sapling pool, because invoice addresses have no Sapling receiver.
- **Reproducible build of the page.** Crate versions are locked, but the toolchain image is pinned by tag, not by digest.
- **Kazakh texts added after the hackathon** were not reviewed by a native speaker.

## After the hackathon

The submitted version is commit `f912a80`. The judges' feedback and a code review after it pointed out the problems below (in our words). Each row says what the code does now.

| Remark | What changed |
|---|---|
| The operator's server holds every user's viewing key and can see their wallet history. | Private mode was added: the key stays in the browser, the bot gets invoice addresses and the payments found to them. Regular mode still exists and is now described as “the key is stored on the operator's server”; `/start` and `/help` put `/private` first. The trust did not disappear, it moved: see [Limits of private mode](#limits-of-private-mode). |
| Income was dated by the moment the bot noticed the payment, not by the block. | The income date is the block time in both modes: from the wallet's transaction list in regular mode, from the block the bot fetches itself in private mode. The rate is the rate at block time, and a row that had to use a later rate is marked (`rate_basis` column, a note under `/report`). The “paid after expiry” flag uses block time too. |
| The viewing key was passed to zcash-devtool on the command line. | The key goes to devtool on stdin. A patch to `init-fvk` is applied in the Dockerfile; there is no argument fallback. See [The key in regular mode](#the-key-in-regular-mode). |
| There was no way to remove the key from the server. | `/disconnect` removes the wallet with the key. `/disconnect all` also removes all records. The reply says what the bot cannot remove. |
| The bot said the key message was deleted even when Telegram refused to delete it. | The bot says which of the two happened. On failure it asks the user to delete the message and to treat the key as seen by Telegram. `/connect`, `/private` and `/disconnect` are refused outside private chats, and keys sent as plain messages are deleted too. |
| A payment counted after a single block. | `MIN_CONFIRMATIONS` (default 3). “Seen, 1 of 3” first, “paid” after that. A payment that leaves the chain before it counts is removed and reported. See [Confirmations](#confirmations). |
| The who-sees-what table promised more than the code gave. | The table was rewritten for both modes. It now says that the lightwalletd server learns the wallet's transaction ids in regular mode, that the server stores the key in plain text, that Telegram receives the message with the key, and who can take the key in private mode. The `/privacy` text in the bot says the same in short form. |

Found in the same review and fixed:

- devtool's default build asked the lightwalletd server about the wallet's transparent addresses. The image is built without that feature.
- Two `/connect` messages sent at once could delete the wallet that the first one had just created. `/connect` and `/disconnect` of one user now run strictly one after another.
- A payment whose block was later replaced stayed counted. Now a payment counts only after `MIN_CONFIRMATIONS`, and until then it follows the chain.

Still open: the check of amount and recipient in private mode, the page being served by the operator, a public address for the page, and everything in [Not verified yet](#not-verified-yet).

## Existing work and AI assistance

- **Before Build Weekend (Dec 15–18):** research, a technical spike proving that a view-only wallet sees a shielded testnet payment with memo, building zcash-devtool in Docker, and the project skeleton (ZIP-321 builder, `list-tx` parser, tests).
- **During Build Weekend:** the bot, invoices, watcher, income report, accountant flow, README.
- **After Build Weekend (late December):** private mode (page, WebAssembly module, page API), confirmations, `/disconnect`, the devtool patches, block-time income dates. Not part of the submitted version.
- **Reused:** zcash-devtool (MIT/Apache-2.0) and its dependencies (librustzcash), aiogram (MIT), aiohttp (Apache-2.0), grpcio (Apache-2.0), wasm-bindgen (MIT/Apache-2.0), qrcode (BSD), httpx (BSD), python-dotenv (BSD).
- **AI assistance:** most of the code and documentation was written with Claude (Anthropic) under the participant's direction; the participant defined the product, made the decisions and tested the flows.

## Submitted version and demo

- Repository: this GitHub repository.
- Submitted version: the full commit hash given in the submission form (`f912a80`). The work described in [After the hackathon](#after-the-hackathon) came later.
- Demo video: posted in the Zcash Build Weekend Telegram Submissions topic.
