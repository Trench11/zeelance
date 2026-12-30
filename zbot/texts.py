"""Тексты бота на русском, казахском и английском."""

from __future__ import annotations

T: dict[str, dict[str, str]] = {
    "start": {
        "ru": (
            "👋 <b>Zeelance</b> — приватные счета и учёт доходов фрилансера на Zcash.\n\n"
            "1. Подключите кошелёк <b>ключом просмотра</b>. С ним видны входящие платежи, но потратить деньги <b>нельзя</b>.\n"
            "   • /private (рекомендуем): ключ остаётся в вашем браузере. Платежи замечает страница, пока она открыта.\n"
            "   • /connect: ключ хранится на сервере оператора бота, бот сам следит за платежами. Удалить ключ с сервера: /disconnect\n"
            "2. Выставьте счёт в тенге: <code>/invoice 15000 Логотип для кафе</code>\n"
            "3. Перешлите карточку заказчику — он оплатит из любого кошелька Zcash.\n"
            "4. Бот сам напишет «✅ Оплачено».\n"
            "5. Отчёт о доходах в ₸ за месяц: /report\n\n"
            "⚠️ Прототип в тестовой сети Zcash (TAZ, без реальной ценности). /help — все команды. /lang — қазақша / English"
        ),
        "en": (
            "👋 <b>Zeelance</b> — private invoices and income records for freelancers, on Zcash.\n\n"
            "1. Connect your wallet with a <b>viewing key</b>. It shows incoming payments and <b>cannot spend</b> your money.\n"
            "   • /private (recommended): the key stays in your browser. The page notices payments while it is open.\n"
            "   • /connect: the key is stored on the bot operator's server and the bot watches payments itself. Remove the key from the server: /disconnect\n"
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
            "/private — приватный режим (рекомендуем): ключ просмотра остаётся в вашем браузере\n"
            "/connect &lt;UFVK&gt; [birthday] — обычный режим: ключ просмотра хранится на сервере оператора\n"
            "/disconnect — удалить ключ с сервера; /disconnect all — удалить и все записи\n"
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
            "/private — private mode (recommended): the viewing key stays in your browser\n"
            "/connect &lt;UFVK&gt; [birthday] — regular mode: the viewing key is stored on the operator's server\n"
            "/disconnect — remove the key from the server; /disconnect all — remove all records too\n"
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
        "ru": "Сначала подключите кошелёк.\n/private (рекомендуем): ключ просмотра остаётся в вашем браузере.\n/connect: ключ хранится на сервере оператора.",
        "en": "Connect a wallet first.\n/private (recommended): the viewing key stays in your browser.\n/connect: the key is stored on the operator's server.",
    },
    "connect_usage": {
        "ru": (
            "<b>Обычный режим.</b> Ключ просмотра хранится на сервере оператора бота, и бот сам следит за платежами. "
            "Оператор сервера может видеть все входящие и исходящие платежи этого кошелька. Потратить деньги ключом просмотра нельзя.\n\n"
            "Пришлите одним сообщением: <code>/connect uviewtest1…</code>\n"
            "Ключ просмотра (UFVK) можно экспортировать в настройках кошелька. Бот попробует сразу удалить ваше сообщение из чата. "
            "Удалить ключ с сервера: /disconnect\n\n"
            "Не хотите передавать ключ серверу? Тогда /private. Ключи для траты и seed-фразу не присылайте никогда."
        ),
        "en": (
            "<b>Regular mode.</b> The viewing key is stored on the bot operator's server and the bot watches payments itself. "
            "The server operator can see every incoming and outgoing payment of that wallet. A viewing key cannot spend funds.\n\n"
            "Send in one message: <code>/connect uviewtest1…</code>\n"
            "Export the viewing key (UFVK) from your wallet settings. The bot will try to delete your message from the chat right away. "
            "Remove the key from the server: /disconnect\n\n"
            "Do not want to hand the key to a server? Use /private. Never send spending keys or seed phrases."
        ),
    },
    "connect_bad_key": {
        "ru": "Это не похоже на ключ просмотра testnet (должен начинаться с <code>uviewtest1</code>). Ключи для траты и seed-фразу <b>никогда</b> не присылайте.",
        "en": "This doesn't look like a testnet viewing key (should start with <code>uviewtest1</code>). <b>Never</b> send spending keys or seed phrases.",
    },
    "connect_already": {
        "ru": "Кошелёк уже подключён ✅ Чтобы подключить другой ключ, сначала удалите этот: /disconnect",
        "en": "Wallet is already connected ✅ To connect another key, remove this one first: /disconnect",
    },
    # удалено сообщение с ключом или нет, говорят отдельные тексты key_deleted / key_not_deleted
    "connect_wait": {
        "ru": "Подключаю кошелёк, это займёт до минуты…",
        "en": "Connecting the wallet, up to a minute…",
    },
    "connect_ok": {
        "ru": (
            "✅ Кошелёк подключён в режиме <b>только просмотр</b>.\n"
            "Ключ просмотра хранится на сервере оператора. Бот видит входящие платежи, но не может отправить ваши деньги. "
            "Удалить ключ с сервера: /disconnect\n"
            "Теперь выставьте счёт: <code>/invoice 15000 Логотип</code>"
        ),
        "en": (
            "✅ Wallet connected in <b>view-only</b> mode.\n"
            "The viewing key is stored on the operator's server. The bot sees incoming payments but cannot send your funds. "
            "Remove the key from the server: /disconnect\n"
            "Now issue an invoice: <code>/invoice 15000 Logo</code>"
        ),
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
            "• <b>Блокчейн:</b> защищённый перевод. Суммы, отправителя, получателя и записки не видно.\n"
            "• <b>Заказчик:</b> адрес, сумму и описание своего счёта. У каждого счёта свой адрес, другие ваши платежи заказчик не видит.\n"
            "• <b>Telegram:</b> всю переписку с ботом: счета, уведомления об оплате, отчёты. "
            "В обычном режиме ещё и сообщение с ключом: бот пробует удалить его из чата, но через Telegram оно уже прошло. "
            "В приватном режиме: ссылку на страницу. Ключа в ссылке нет. "
            "Открывайте её в обычном браузере: что видит встроенный браузер Telegram, мы не проверяли.\n\n"
            "<b>Обычный режим (/connect)</b>\n"
            "• <b>Сервер оператора бота</b> хранит ключ просмотра открытым текстом в файлах кошелька. "
            "С этим ключом видна вся история кошелька: входящие и исходящие платежи, суммы, записки. "
            "Потратить деньги им нельзя. Удалить ключ с сервера: /disconnect\n"
            "• <b>Сервер блоков (zec.rocks)</b> видит IP-адрес бота, время синхронизации и номера транзакций вашего кошелька, "
            "которые бот у него скачивает. Сумм, адресов и записок не видит.\n\n"
            "<b>Приватный режим (/private)</b>\n"
            "• <b>Ключ просмотра</b> хранится в вашем браузере открытым текстом. Серверу он не передаётся.\n"
            "• <b>Сервер оператора бота</b> видит ваши счета и оплаты по ним (номер транзакции, сумма, блок), "
            "ваш IP-адрес и время, когда страница открыта. Остальных платежей кошелька не видит.\n"
            "• <b>Страницу отдаёт сервер оператора.</b> Тот, кто её отдаёт (оператор, взломщик сервера, прокси перед сервером), "
            "может подменить код страницы и забрать ключ.\n"
            "• <b>Что бот проверяет сам:</b> транзакция есть в блоке, время берётся из блока, платёж ждёт подтверждений. "
            "Сумму и получателя бот берёт со слов страницы.\n"
            "• <b>Сервер блоков (zec.rocks)</b> видит IP-адрес бота и номера блоков, которые тот запрашивает. Ваш IP-адрес он не видит.\n"
            "• <b>Ссылка</b> открывает страницу любому, у кого она есть. Если ссылка попала к другим, отправьте /private: "
            "бот выдаст новую, старая перестанет работать.\n\n"
            "Потратить ваши деньги не может никто из них: ключ просмотра этого не позволяет.\n"
            "Цена в ₸ — пересчёт по курсу, а не расчёт в тенге."
        ),
        "en": (
            "🔒 <b>Who sees what</b>\n"
            "• <b>Blockchain:</b> a shielded transfer. No amount, sender, recipient or memo is visible.\n"
            "• <b>Your client:</b> the address, amount and description of their invoice. Each invoice has its own address, so the client does not see your other payments.\n"
            "• <b>Telegram:</b> your whole chat with the bot: invoices, payment notices, reports. "
            "In regular mode also the message with your key: the bot tries to delete it from the chat, but it has already passed through Telegram. "
            "In private mode: the link to the page. The link does not contain the key. "
            "Open it in an ordinary browser: we have not checked what Telegram's built-in browser can see.\n\n"
            "<b>Regular mode (/connect)</b>\n"
            "• <b>The bot operator's server</b> stores the viewing key in plain text in the wallet files. "
            "The key shows the whole history of that wallet: incoming and outgoing payments, amounts, memos. "
            "It cannot spend funds. Remove the key from the server: /disconnect\n"
            "• <b>The block server (zec.rocks)</b> sees the bot's IP address, sync times and the ids of your wallet's transactions "
            "that the bot downloads from it. It does not see amounts, addresses or memos.\n\n"
            "<b>Private mode (/private)</b>\n"
            "• <b>The viewing key</b> is stored in your browser in plain text. It is not sent to the server.\n"
            "• <b>The bot operator's server</b> sees your invoices and the payments to them (transaction id, amount, block), "
            "your IP address and when the page is open. It does not see the wallet's other payments.\n"
            "• <b>The page is served by the operator's server.</b> Whoever serves it (the operator, someone who broke into the server, "
            "a proxy in front of it) can change the page code and take the key.\n"
            "• <b>What the bot checks itself:</b> the transaction is in the block, the time comes from the block, the payment waits for confirmations. "
            "It takes the amount and the recipient on the page's word.\n"
            "• <b>The block server (zec.rocks)</b> sees the bot's IP address and the block numbers it asks for. It does not see your IP address.\n"
            "• <b>The link</b> opens the page for anyone who has it. If it got to someone else, send /private: "
            "the bot gives a new link and the old one stops working.\n\n"
            "None of them can spend your money: a viewing key does not allow that.\n"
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
