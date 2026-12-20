"""Тексты бота на русском, казахском и английском."""

from __future__ import annotations

T: dict[str, dict[str, str]] = {
    "start": {
        "ru": (
            "👋 <b>Zeelance</b> — приватные счета и учёт доходов фрилансера на Zcash.\n\n"
            "1. Подключите кошелёк <b>ключом просмотра</b>: /connect &lt;UFVK&gt;\n"
            "   Бот видит входящие платежи, но <b>не может потратить</b> деньги.\n"
            "2. Выставьте счёт в тенге: <code>/invoice 15000 Логотип для кафе</code>\n"
            "3. Перешлите карточку заказчику — он оплатит из любого кошелька Zcash.\n"
            "4. Бот сам напишет «✅ Оплачено».\n"
            "5. Отчёт о доходах в ₸ за месяц: /report\n\n"
            "⚠️ Прототип в тестовой сети Zcash (TAZ, без реальной ценности). /help — все команды. /lang — қазақша / English"
        ),
        "en": (
            "👋 <b>Zeelance</b> — private invoices and income records for freelancers, on Zcash.\n\n"
            "1. Connect your wallet with a <b>viewing key</b>: /connect &lt;UFVK&gt;\n"
            "   The bot sees incoming payments but <b>cannot spend</b> your money.\n"
            "2. Issue an invoice in KZT: <code>/invoice 15000 Logo for a cafe</code>\n"
            "3. Forward the card to your client — they pay from any Zcash wallet.\n"
            "4. The bot tells you “✅ Paid”.\n"
            "5. Monthly income report in KZT: /report\n\n"
            "⚠️ Prototype on Zcash testnet (TAZ, no real value). /help — all commands. /lang — русский / қазақша"
        ),
    },
    "help": {
        "ru": (
            "<b>Команды</b>\n"
            "/connect &lt;UFVK&gt; [birthday] — подключить кошелёк ключом просмотра\n"
            "/invoice &lt;сумма ₸&gt; &lt;описание&gt; — новый счёт\n"
            "/invoices — последние счета и их статус\n"
            "/report [ГГГГ-ММ] — доходы за месяц (CSV для бухгалтера)\n"
            "/tax [ГГГГ-H1|H2] — черновик налоговой декларации\n"
            "/accountant — как дать бухгалтеру проверить доходы\n"
            "/privacy — кто что видит\n"
            "/lang — язык"
        ),
        "en": (
            "<b>Commands</b>\n"
            "/connect &lt;UFVK&gt; [birthday] — connect a wallet with a viewing key\n"
            "/invoice &lt;amount KZT&gt; &lt;description&gt; — new invoice\n"
            "/invoices — recent invoices and their status\n"
            "/report [YYYY-MM] — monthly income (CSV for your accountant)\n"
            "/tax [YYYY-H1|H2] — tax return draft\n"
            "/accountant — how your accountant can verify your income\n"
            "/privacy — who sees what\n"
            "/lang — language"
        ),
    },
    "lang_set": {"ru": "Язык: русский 🇰🇿", "en": "Language: English 🇬🇧"},
    "need_connect": {
        "ru": "Сначала подключите кошелёк: /connect &lt;ключ просмотра UFVK&gt;",
        "en": "Connect a wallet first: /connect &lt;UFVK viewing key&gt;",
    },
    "connect_usage": {
        "ru": "Пришлите: <code>/connect uviewtest1…</code>\nКлюч просмотра (UFVK) можно экспортировать в настройках кошелька. Он позволяет только <b>видеть</b> платежи.",
        "en": "Send: <code>/connect uviewtest1…</code>\nExport the viewing key (UFVK) from your wallet settings. It only lets the bot <b>see</b> payments.",
    },
    "connect_bad_key": {
        "ru": "Это не похоже на ключ просмотра testnet (должен начинаться с <code>uviewtest1</code>). Ключи для траты и seed-фразу <b>никогда</b> не присылайте.",
        "en": "This doesn't look like a testnet viewing key (should start with <code>uviewtest1</code>). <b>Never</b> send spending keys or seed phrases.",
    },
    "connect_already": {"ru": "Кошелёк уже подключён ✅", "en": "Wallet is already connected ✅"},
    "connect_wait": {
        "ru": "🔐 Сообщение с ключом удалено из чата. Подключаю кошелёк, это займёт до минуты…",
        "en": "🔐 The message with your key was deleted from the chat. Connecting the wallet, up to a minute…",
    },
    "connect_ok": {
        "ru": "✅ Кошелёк подключён в режиме <b>только просмотр</b>.\nБот видит входящие платежи, но физически не может отправить ваши деньги.\nТеперь выставьте счёт: <code>/invoice 15000 Логотип</code>",
        "en": "✅ Wallet connected in <b>view-only</b> mode.\nThe bot sees incoming payments but physically cannot send your funds.\nNow issue an invoice: <code>/invoice 15000 Logo</code>",
    },
    "connect_fail": {"ru": "Не удалось подключить кошелёк: {err}", "en": "Could not connect the wallet: {err}"},
    "invoice_usage": {
        "ru": "Пример: <code>/invoice 15000 Логотип для кафе</code> (сумма в тенге, затем описание)",
        "en": "Example: <code>/invoice 15000 Logo for a cafe</code> (amount in KZT, then description)",
    },
    "rate_fail": {
        "ru": "Не удалось получить курс ZEC/₸, попробуйте через минуту.",
        "en": "Could not fetch the ZEC/KZT rate, try again in a minute.",
    },
    "node_fail": {
        "ru": "Сеть Zcash сейчас недоступна ({err}). Попробуйте ещё раз через минуту.",
        "en": "Zcash network is unavailable right now ({err}). Try again in a minute.",
    },
    "invoice_card": {
        "ru": (
            "🧾 <b>Счёт {number}</b>\n"
            "{description}\n\n"
            "Сумма: <b>{kzt} ₸</b> = <b>{zec} ZEC</b>\n"
            "Курс: 1 ZEC = {rate} ₸ (CoinGecko, зафиксирован в счёте)\n"
            "Действует до: {expires} UTC\n\n"
            "Отсканируйте QR в кошельке Zcash или откройте ссылку ниже. "
            "Сумма и номер счёта уже внутри. Перевод защищённый: сумму и получателя не видно в блокчейне.\n"
            "<i>testnet · TAZ</i>"
        ),
        "en": (
            "🧾 <b>Invoice {number}</b>\n"
            "{description}\n\n"
            "Amount: <b>{kzt} KZT</b> = <b>{zec} ZEC</b>\n"
            "Rate: 1 ZEC = {rate} KZT (CoinGecko, locked for this invoice)\n"
            "Valid until: {expires} UTC\n\n"
            "Scan the QR with a Zcash wallet or open the link below. "
            "Amount and invoice number are included. Shielded transfer: amount and recipient are not visible on-chain.\n"
            "<i>testnet · TAZ</i>"
        ),
    },
    "invoice_link": {
        "ru": "Ссылка на оплату (нажмите, чтобы скопировать):\n<code>{uri}</code>",
        "en": "Payment link (tap to copy):\n<code>{uri}</code>",
    },
    "ev_pending": {
        "ru": "⏳ <b>{number}</b>: платёж {zec} ZEC замечен в сети, ждём подтверждения блоком…",
        "en": "⏳ <b>{number}</b>: payment of {zec} ZEC seen on the network, waiting for a block…",
    },
    "ev_paid": {
        "ru": "✅ <b>{number} оплачен</b>\n{description}\nПолучено: <b>{zec} ZEC</b> (≈ {kzt} ₸ по курсу на момент оплаты)\nБлок: {height}\nТранзакция: <code>{txid}</code>",
        "en": "✅ <b>{number} paid</b>\n{description}\nReceived: <b>{zec} ZEC</b> (≈ {kzt} KZT at the rate at receipt)\nBlock: {height}\nTransaction: <code>{txid}</code>",
    },
    "ev_overpaid": {
        "ru": "\n💡 Переплата: {extra} ZEC — можно вернуть заказчику.",
        "en": "\n💡 Overpaid by {extra} ZEC — you may refund the client.",
    },
    "ev_partial": {
        "ru": "⚠️ <b>{number} оплачен частично</b>: получено {zec} из {total} ZEC, не хватает <b>{missing} ZEC</b>.\nЗаказчик может доплатить на тот же адрес — бот засчитает.",
        "en": "⚠️ <b>{number} partially paid</b>: received {zec} of {total} ZEC, <b>{missing} ZEC</b> missing.\nThe client can top up to the same address — the bot will count it.",
    },
    "ev_late": {"ru": "\n⌛ Оплачен после срока счёта.", "en": "\n⌛ Paid after the invoice expired."},
    "ev_memo": {
        "ru": "\nℹ️ В платеже нет номера счёта в записке — засчитан по уникальному адресу счёта.",
        "en": "\nℹ️ The payment memo has no invoice number — matched by the invoice's unique address.",
    },
    "ev_orphan": {
        "ru": "💰 Получен платёж <b>{zec} ZEC</b> без счёта (на основной адрес). Записка: {memo}\nТранзакция: <code>{txid}</code>",
        "en": "💰 Received <b>{zec} ZEC</b> without an invoice (to your main address). Memo: {memo}\nTransaction: <code>{txid}</code>",
    },
    "net_down": {
        "ru": "📡 Не могу связаться с сетью Zcash ({err}). Продолжаю пробовать — платежи не потеряются, бот увидит их после восстановления.",
        "en": "📡 Can't reach the Zcash network ({err}). Still retrying — no payments will be lost, the bot will see them once it recovers.",
    },
    "net_up": {"ru": "📡 Связь с сетью Zcash восстановлена.", "en": "📡 Zcash network connection restored."},
    "no_invoices": {"ru": "Счетов пока нет. Создайте: /invoice 15000 Логотип", "en": "No invoices yet. Create one: /invoice 15000 Logo"},
    "invoices_title": {"ru": "<b>Последние счета</b>", "en": "<b>Recent invoices</b>"},
    "report_usage": {"ru": "Формат: /report 2026-12", "en": "Format: /report 2026-12"},
    "report_empty": {"ru": "За {period} подтверждённых поступлений нет.", "en": "No confirmed income for {period}."},
    "report_summary": {
        "ru": (
            "📊 <b>Доходы за {period}</b>\n"
            "Поступлений: {count}\n"
            "Итого: <b>{zec} ZEC ≈ {kzt} ₸</b> (по курсу на момент каждого поступления)\n\n"
            "Файл CSV можно передать бухгалтеру или перенести в декларацию. "
            "У каждой строки есть номер транзакции: её можно проверить ключом просмотра в любом кошельке Zcash.\n"
            "🧾 Оценка налога при ставке 4% (самозанятый или ИП на упрощёнке): <b>≈ {tax} ₸</b>\n<i>Ставка ИП на упрощёнке 2–6% зависит от маслихата (НК РК 2026). Это не налоговая консультация. Черновик декларации: /tax</i>"
        ),
        "en": (
            "📊 <b>Income for {period}</b>\n"
            "Payments: {count}\n"
            "Total: <b>{zec} ZEC ≈ {kzt} KZT</b> (at the rate at the moment of each payment)\n\n"
            "Give the CSV to your accountant or use it for your tax return. "
            "Each row has a transaction id that can be verified with the viewing key in any Zcash wallet.\n"
            "🧾 Tax estimate at 4% (Kazakhstan self-employed / simplified IE): <b>≈ {tax} KZT</b>\n<i>Not tax advice. Tax return draft: /tax</i>"
        ),
    },
    "accountant": {
        "ru": (
            "🧮 <b>Бухгалтеру</b>\n\n"
            "<b>Вариант 1 — отчёт.</b> /report даёт CSV: дата, счёт, сумма в ZEC, курс и сумма в ₸ на момент получения, номер транзакции. "
            "Бухгалтер видит только то, что вы отправили.\n\n"
            "<b>Вариант 2 — независимая проверка.</b> Передайте бухгалтеру <b>ключ просмотра</b> (UFVK) своего кошелька для доходов. "
            "Импортировав его в любой кошелёк Zcash, бухгалтер сам увидит все поступления и сверит их с отчётом — без доверия к боту.\n\n"
            "⚠️ Ключ просмотра показывает <b>всю</b> историю этого кошелька и его нельзя «отозвать». "
            "Поэтому держите для рабочих доходов отдельный кошелёк или аккаунт. Тратить деньги с ключом просмотра нельзя."
        ),
        "en": (
            "🧮 <b>For your accountant</b>\n\n"
            "<b>Option 1 — report.</b> /report gives a CSV: date, invoice, ZEC amount, rate and KZT value at receipt, transaction id. "
            "Your accountant sees only what you send.\n\n"
            "<b>Option 2 — independent check.</b> Give your accountant the <b>viewing key</b> (UFVK) of your income wallet. "
            "Imported into any Zcash wallet, it shows every incoming payment so they can reconcile the report without trusting the bot.\n\n"
            "⚠️ A viewing key reveals the <b>whole</b> history of that wallet and cannot be revoked. "
            "Keep a separate wallet or account for business income. A viewing key cannot spend funds."
        ),
    },
    "privacy": {
        "ru": (
            "🔒 <b>Кто что видит</b>\n"
            "• <b>Блокчейн:</b> защищённый перевод — не видно ни суммы, ни отправителя, ни получателя, ни записки.\n"
            "• <b>Бот:</b> входящие платежи на ваш кошелёк (сумма, записка, время), ваши счета и Telegram ID. Потратить деньги не может — у него только ключ просмотра.\n"
            "• <b>Telegram:</b> переписку с ботом, в том числе карточки счетов.\n"
            "• <b>Сервер zec.rocks:</b> IP-адрес бота и время синхронизации, но не ваши платежи.\n"
            "• <b>Заказчик:</b> адрес этого счёта (у каждого счёта свой), но не ваши другие платежи.\n"
            "Цена в ₸ — пересчёт по курсу, а не расчёт в тенге."
        ),
        "en": (
            "🔒 <b>Who sees what</b>\n"
            "• <b>Blockchain:</b> shielded transfer — no amount, sender, recipient or memo is visible.\n"
            "• <b>The bot:</b> incoming payments to your wallet (amount, memo, time), your invoices and Telegram ID. It cannot spend — it only holds a viewing key.\n"
            "• <b>Telegram:</b> your chat with the bot, including invoice cards.\n"
            "• <b>zec.rocks server:</b> the bot's IP address and sync times, not your payments.\n"
            "• <b>Your client:</b> this invoice's address (unique per invoice), not your other payments.\n"
            "The KZT price is a conversion at the market rate, not a settlement in tenge."
        ),
    },
}

from .texts_extra import KK, NEW  # noqa: E402

T.update(NEW)
for _k, _v in KK.items():
    T[_k]["kk"] = _v
LANGS = ("ru", "kk", "en")

STATUS_ICON = {"open": "🕓", "pending": "⏳", "partial": "⚠️", "paid": "✅", "overpaid": "✅", "expired": "⌛"}


def t(key: str, lang: str, **kw) -> str:
    text = T[key].get(lang) or T[key]["ru"]
    return text.format(**kw) if kw else text
