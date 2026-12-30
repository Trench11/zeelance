"""Новые тексты (чек заказчику, налоги) и казахский перевод всех текстов."""

from __future__ import annotations

NEW: dict[str, dict[str, str]] = {
    "client_link": {
        "ru": "👤 Ссылка для заказчика (откроет счёт в боте и пришлёт ему чек после оплаты):\n{link}",
        "en": "👤 Link for your client (opens the invoice in the bot and sends them a receipt once paid):\n{link}",
        "kk": "👤 Тапсырыс берушіге сілтеме (шотты ботта ашады және төлемнен кейін түбіртек жібереді):\n{link}",
    },
    "client_intro": {
        "ru": "Вам выставлен счёт через Zeelance. Оплатите из любого кошелька Zcash — после оплаты здесь придёт подтверждение.",
        "en": "You received an invoice via Zeelance. Pay from any Zcash wallet — a confirmation will arrive here once paid.",
        "kk": "Сізге Zeelance арқылы шот жіберілді. Кез келген Zcash әмиянынан төлеңіз — төлемнен кейін осында растау келеді.",
    },
    "client_bad": {
        "ru": "Счёт не найден или уже закрыт.",
        "en": "Invoice not found or already closed.",
        "kk": "Шот табылмады немесе жабылған.",
    },
    "client_paid": {
        "ru": "✅ <b>Оплата по счёту {number} получена</b>\nСумма: {zec} ZEC\nТранзакция: <code>{txid}</code>\nСпасибо!",
        "en": "✅ <b>Payment for invoice {number} received</b>\nAmount: {zec} ZEC\nTransaction: <code>{txid}</code>\nThank you!",
        "kk": "✅ <b>{number} шоты бойынша төлем алынды</b>\nСомасы: {zec} ZEC\nТранзакция: <code>{txid}</code>\nРақмет!",
    },
    "client_partial": {
        "ru": "⚠️ По счёту {number} получено {zec} из {total} ZEC. Не хватает <b>{missing} ZEC</b> — доплатите на тот же адрес.",
        "en": "⚠️ Invoice {number}: received {zec} of {total} ZEC. <b>{missing} ZEC</b> missing — top up to the same address.",
        "kk": "⚠️ {number} шоты: {total} ZEC ішінен {zec} ZEC алынды. <b>{missing} ZEC</b> жетпейді — сол мекенжайға қосымша төлеңіз.",
    },
    # Подтверждения: платёж в свежем блоке ещё не засчитан и может выпасть из цепочки
    "ev_seen": {
        "ru": "⏳ <b>{number}</b>: платёж {zec} ZEC в блоке {height}. Подтверждений: {have} из {need}. Напишу, когда платёж подтвердится.",
        "en": "⏳ <b>{number}</b>: payment of {zec} ZEC is in block {height}. Confirmations: {have} of {need}. I will tell you when it is confirmed.",
        "kk": "⏳ <b>{number}</b>: {zec} ZEC төлемі {height} блогында. Растаулар: {need} ішінен {have}. Төлем расталғанда хабарлаймын.",
    },
    "ev_dropped": {
        "ru": (
            "⚠️ <b>{number}</b>: платёж {zec} ZEC выпал из цепочки. Блок {height}, в котором он был, заменён другим.\n"
            "Платёж не засчитан. Если он снова попадёт в блок, я сообщу.\n"
            "Транзакция: <code>{txid}</code>"
        ),
        "en": (
            "⚠️ <b>{number}</b>: the payment of {zec} ZEC dropped out of the chain. Block {height}, which contained it, was replaced.\n"
            "The payment is not counted. If it gets into a block again, I will tell you.\n"
            "Transaction: <code>{txid}</code>"
        ),
        "kk": (
            "⚠️ <b>{number}</b>: {zec} ZEC төлемі тізбектен түсіп қалды. Ол тұрған {height} блогы басқа блокпен ауыстырылды.\n"
            "Төлем есепке алынбады. Ол қайтадан блокқа түссе, хабарлаймын.\n"
            "Транзакция: <code>{txid}</code>"
        ),
    },
    "ev_dropped_unmined": {
        "ru": (
            "⚠️ <b>{number}</b>: платёж {zec} ZEC не попал в блок, срок транзакции истёк.\n"
            "Платёж не засчитан. Заказчику нужно отправить его заново.\n"
            "Транзакция: <code>{txid}</code>"
        ),
        "en": (
            "⚠️ <b>{number}</b>: the payment of {zec} ZEC did not get into a block and the transaction expired.\n"
            "The payment is not counted. The client needs to send it again.\n"
            "Transaction: <code>{txid}</code>"
        ),
        "kk": (
            "⚠️ <b>{number}</b>: {zec} ZEC төлемі блокқа түспеді, транзакцияның мерзімі өтті.\n"
            "Төлем есепке алынбады. Тапсырыс беруші оны қайта жіберуі керек.\n"
            "Транзакция: <code>{txid}</code>"
        ),
    },
    "tax_usage": {
        "ru": "Формат: /tax 2026-H2 (полугодие) или /tax 2026 (год)",
        "en": "Format: /tax 2026-H2 (half-year) or /tax 2026 (year)",
        "kk": "Пішімі: /tax 2026-H2 (жарты жыл) немесе /tax 2026 (жыл)",
    },
    "tax_empty": {
        "ru": "За {period} подтверждённых доходов нет.",
        "en": "No confirmed income for {period}.",
        "kk": "{period} кезеңінде расталған табыс жоқ.",
    },
    "tax_summary": {
        "ru": (
            "🧾 <b>Черновик для налоговой декларации · {period}</b>\n\n"
            "{months}\n"
            "Доход за период: <b>{kzt} ₸</b> ({count} поступл.)\n"
            "Налог по ставке {rate}%: <b>≈ {tax} ₸</b>\n\n"
            "ИП на упрощёнке сдаёт декларацию раз в полугодие (форма 910.00) в cabinet.salyk.kz, самозанятый платит ежемесячно в e-Salyk. "
            "Доход взят в тенге по курсу на момент каждой оплаты; каждую строку файла можно проверить ключом просмотра.\n"
            "<i>Это черновик-расчёт, а не поданная декларация и не налоговая консультация. Ставку (2–6%) и форму сверьте с бухгалтером.</i>"
        ),
        "en": (
            "🧾 <b>Tax return draft · {period}</b>\n\n"
            "{months}\n"
            "Income for the period: <b>{kzt} KZT</b> ({count} payments)\n"
            "Tax at {rate}%: <b>≈ {tax} KZT</b>\n\n"
            "In Kazakhstan a simplified-regime IE files every half-year (form 910.00) at cabinet.salyk.kz; self-employed pay monthly in e-Salyk. "
            "Income is in KZT at the rate at the moment of each payment; every row can be verified with the viewing key.\n"
            "<i>A draft calculation, not a filed return and not tax advice. Check the rate (2–6%) and the form with your accountant.</i>"
        ),
        "kk": (
            "🧾 <b>Салық декларациясының жобасы · {period}</b>\n\n"
            "{months}\n"
            "Кезеңдегі табыс: <b>{kzt} ₸</b> ({count} түсім)\n"
            "{rate}% мөлшерлемесі бойынша салық: <b>≈ {tax} ₸</b>\n\n"
            "Оңайлатылған режимдегі ЖК декларацияны жарты жылда бір рет (910.00 нысаны) cabinet.salyk.kz арқылы тапсырады, өзін-өзі жұмыспен қамтығандар e-Salyk-та ай сайын төлейді. "
            "Табыс әр төлем сәтіндегі бағам бойынша теңгемен есептелген; файлдың әр жолын қарау кілтімен тексеруге болады.\n"
            "<i>Бұл тапсырылған декларация емес, есептеу жобасы және салық кеңесі емес. Мөлшерлеме (2–6%) мен нысанды бухгалтермен тексеріңіз.</i>"
        ),
    },
    # --- приватный режим: ключ просмотра остаётся в браузере ---------------------
    "private_link": {
        "ru": (
            "🔐 <b>Приватный режим</b>\n\n"
            "Откройте страницу и вставьте в неё ключ просмотра:\n{link}\n\n"
            "• Ключ остаётся в вашем браузере. Боту и серверу он не передаётся.\n"
            "• Платежи замечает сама страница, поэтому они видны, только пока она открыта. "
            "Откроете её позже — она просмотрит пропущенные блоки.\n"
            "• Сервер видит счета, выставленные через бота, оплаты по ним, ваш IP-адрес и время, когда страница открыта.\n\n"
            "Ссылка личная, не пересылайте её. Команда /private ещё раз выдаст новую ссылку, старая перестанет работать. "
            "Обычный режим: /connect"
        ),
        "en": (
            "🔐 <b>Private mode</b>\n\n"
            "Open the page and paste your viewing key into it:\n{link}\n\n"
            "• The key stays in your browser. It is not sent to the bot or the server.\n"
            "• The page itself notices payments, so they are seen only while it is open. "
            "Open it later and it will go through the blocks it missed.\n"
            "• The server sees the invoices issued through the bot, payments to them, your IP address and when the page is open.\n\n"
            "The link is personal, do not forward it. Sending /private again gives a new link and the old one stops working. "
            "Regular mode: /connect"
        ),
        "kk": (
            "🔐 <b>Жеке режим</b>\n\n"
            "Бетті ашып, оған қарау кілтін қойыңыз:\n{link}\n\n"
            "• Кілт браузеріңізде қалады. Ботқа да, серверге де жіберілмейді.\n"
            "• Төлемдерді беттің өзі байқайды, сондықтан олар бет ашық тұрғанда ғана көрінеді. "
            "Кейін ашсаңыз, бет өткізіп алған блоктарды қарап шығады.\n"
            "• Сервер бот арқылы жазылған шоттарды, олар бойынша төлемдерді, IP-мекенжайыңызды және беттің қашан ашық тұрғанын көреді.\n\n"
            "Сілтеме жеке, оны ешкімге жібермеңіз. /private командасын қайта жіберсеңіз, жаңа сілтеме беріледі, ескісі жұмысын тоқтатады. "
            "Әдеттегі режим: /connect"
        ),
    },
    "private_hosted_note": {
        "ru": "\n\nℹ️ Ключ, который вы раньше прислали через /connect, приватный режим с сервера не удаляет. Удалить его: /disconnect",
        "en": "\n\nℹ️ Private mode does not remove from the server the key you sent earlier with /connect. To remove it: /disconnect",
        "kk": "\n\nℹ️ Бұрын /connect арқылы жіберген кілтіңізді жеке режим серверден өшірмейді. Оны өшіру: /disconnect",
    },
    "private_on": {
        "ru": (
            "✅ <b>Приватный режим включён.</b> Страница передала адреса для счетов: {count}. Ключ остался на вашем устройстве.\n"
            "Теперь выставляйте счета как обычно: <code>/invoice 15000 Логотип</code>\n"
            "Если страницу открывали не вы, отправьте /private: ссылка сменится."
        ),
        "en": (
            "✅ <b>Private mode is on.</b> The page supplied invoice addresses: {count}. The key stayed on your device.\n"
            "Issue invoices as usual: <code>/invoice 15000 Logo</code>\n"
            "If it was not you who opened the page, send /private: the link will change."
        ),
        "kk": (
            "✅ <b>Жеке режим қосылды.</b> Бет шоттарға арналған мекенжайларды берді: {count}. Кілт құрылғыңызда қалды.\n"
            "Шоттарды әдеттегідей жазыңыз: <code>/invoice 15000 Логотип</code>\n"
            "Егер бетті сіз ашпаған болсаңыз, /private жіберіңіз: сілтеме ауысады."
        ),
    },
    "private_pool_added": {
        "ru": "🔐 Страница приватного режима добавила адреса для счетов: {count} (свободно: {free}). Если страницу открывали не вы, отправьте /private: ссылка сменится, а неиспользованные адреса удалятся.",
        "en": "🔐 The private-mode page added invoice addresses: {count} (free: {free}). If it was not you who opened the page, send /private: the link will change and unused addresses will be removed.",
        "kk": "🔐 Жеке режим беті шоттарға мекенжайлар қосты: {count} (бос: {free}). Егер бетті сіз ашпаған болсаңыз, /private жіберіңіз: сілтеме ауысады, пайдаланылмаған мекенжайлар өшіріледі.",
    },
    "private_pool_empty": {
        "ru": "🔐 В приватном режиме адреса для счетов выдаёт ваша страница, и сейчас их нет. Откройте её и подождите несколько секунд (новая ссылка: /private), затем повторите /invoice.",
        "en": "🔐 In private mode your page supplies invoice addresses, and there are none right now. Open it and wait a few seconds (new link: /private), then send /invoice again.",
        "kk": "🔐 Жеке режимде шоттарға арналған мекенжайларды сіздің бетіңіз береді, қазір олар жоқ. Бетті ашып, бірнеше секунд күтіңіз (жаңа сілтеме: /private), содан кейін /invoice командасын қайталаңыз.",
    },
    "hosted_on": {
        "ru": "↩️ Обычный режим: бот снова сам следит за платежами по ключу просмотра, который хранится на сервере. Ссылка на страницу приватного режима больше не работает.",
        "en": "↩️ Regular mode: the bot watches payments itself again, using the viewing key stored on the server. The private-mode page link no longer works.",
        "kk": "↩️ Әдеттегі режим: бот төлемдерді серверде сақталған қарау кілті арқылы қайтадан өзі бақылайды. Жеке режим бетінің сілтемесі енді жұмыс істемейді.",
    },
    # --- обычный режим: ключ в чате, подключение и отключение -----------------------
    "key_deleted": {
        "ru": "🔐 Сообщение с ключом удалено из чата.",
        "en": "🔐 The message with your key was deleted from the chat.",
        "kk": "🔐 Кілт бар хабарлама чаттан өшірілді.",
    },
    "key_not_deleted": {
        "ru": "⚠️ Не смог удалить ваше сообщение с ключом. Удалите его сами: нажмите на сообщение и выберите «Удалить». Считайте, что этот ключ видел Telegram.",
        "en": "⚠️ I could not delete your message with the key. Delete it yourself: tap the message and choose Delete. Treat this key as seen by Telegram.",
        "kk": "⚠️ Кілт бар хабарламаңызды өшіре алмадым. Оны өзіңіз өшіріңіз: хабарламаны басып, «Жою» дегенді таңдаңыз. Бұл кілтті Telegram көрді деп есептеңіз.",
    },
    "connect_busy": {
        "ru": "Кошелёк уже подключается. Дождитесь ответа, повторять команду не нужно.",
        "en": "The wallet is already being connected. Wait for the reply, there is no need to repeat the command.",
        "kk": "Әмиян қосылып жатыр. Жауапты күтіңіз, команданы қайталаудың қажеті жоқ.",
    },
    "connect_private_only": {
        "ru": "Команда /connect работает только в личном чате с ботом. Если вы прислали сюда ключ, его могли увидеть участники чата: считайте его раскрытым.",
        "en": "The /connect command works only in a private chat with the bot. If you sent a key here, chat members may have seen it: treat it as disclosed.",
        "kk": "/connect командасы тек ботпен жеке чатта жұмыс істейді. Егер осында кілт жіберсеңіз, оны чат қатысушылары көруі мүмкін: кілтті жария болды деп есептеңіз.",
    },
    "private_chat_only": {
        "ru": "Эта команда работает только в личном чате с ботом: её ответ не предназначен для других участников.",
        "en": "This command works only in a private chat with the bot: its reply is not meant for other chat members.",
        "kk": "Бұл команда тек ботпен жеке чатта жұмыс істейді: оның жауабы басқа қатысушыларға арналмаған.",
    },
    "connect_leftover": {
        "ru": "\n⚠️ Файлы неудачной попытки не удалось убрать с сервера. Отправьте /disconnect, чтобы повторить удаление.",
        "en": "\n⚠️ The files of the failed attempt could not be removed from the server. Send /disconnect to try the removal again.",
        "kk": "\n⚠️ Сәтсіз әрекеттің файлдарын серверден өшіру мүмкін болмады. Өшіруді қайталау үшін /disconnect жіберіңіз.",
    },
    "secret_view": {
        "ru": (
            "Это похоже на ключ просмотра. Присылать его обычным сообщением не нужно.\n"
            "• /private (рекомендуем): ключ вставляется на странице и остаётся в вашем браузере.\n"
            "• <code>/connect ключ</code>: ключ хранится на сервере оператора.\n"
            "Ключ из этого сообщения бот не сохранил и не использовал."
        ),
        "en": (
            "This looks like a viewing key. There is no need to send it as a plain message.\n"
            "• /private (recommended): you paste the key into the page and it stays in your browser.\n"
            "• <code>/connect key</code>: the key is stored on the operator's server.\n"
            "The bot did not save or use the key from this message."
        ),
        "kk": (
            "Бұл қарау кілтіне ұқсайды. Оны жай хабарламамен жіберудің қажеті жоқ.\n"
            "• /private (ұсынамыз): кілт бетке қойылады және браузеріңізде қалады.\n"
            "• <code>/connect кілт</code>: кілт оператордың серверінде сақталады.\n"
            "Бот осы хабарламадағы кілтті сақтаған жоқ және пайдаланған жоқ."
        ),
    },
    "secret_spend": {
        "ru": (
            "🚨 Это похоже на ключ для траты или seed-фразу. Их нельзя присылать никому: ни боту, ни людям. "
            "Бот их не сохранил.\n"
            "Если ключ или фраза настоящие, переведите средства на новый кошелёк с новой seed-фразой. Старую считайте раскрытой."
        ),
        "en": (
            "🚨 This looks like a spending key or a seed phrase. Never send them to anyone: not to a bot, not to people. "
            "The bot did not save them.\n"
            "If the key or phrase is real, move the funds to a new wallet with a new seed phrase. Treat the old one as disclosed."
        ),
        "kk": (
            "🚨 Бұл жұмсау кілтіне немесе seed-фразаға ұқсайды. Оларды ешкімге жіберуге болмайды: ботқа да, адамдарға да. "
            "Бот оларды сақтаған жоқ.\n"
            "Егер кілт немесе фраза шынайы болса, қаражатты жаңа seed-фразасы бар жаңа әмиянға аударыңыз. Ескісін жария болды деп есептеңіз."
        ),
    },
    "disconnect_usage": {
        "ru": (
            "/disconnect — удалить ключ просмотра с сервера. Счета и записи о доходах останутся.\n"
            "/disconnect all — удалить ещё и все записи: счета, платежи, адреса и ссылку приватного режима."
        ),
        "en": (
            "/disconnect — remove the viewing key from the server. Invoices and income records stay.\n"
            "/disconnect all — also remove all records: invoices, payments, addresses and the private-mode link."
        ),
        "kk": (
            "/disconnect — қарау кілтін серверден өшіру. Шоттар мен табыс жазбалары қалады.\n"
            "/disconnect all — барлық жазбаларды да өшіру: шоттар, төлемдер, мекенжайлар және жеке режим сілтемесі."
        ),
    },
    "disconnect_queued": {
        "ru": "Кошелёк сейчас подключается. Удалю ключ, как только подключение закончится.",
        "en": "The wallet is being connected right now. I will remove the key as soon as that finishes.",
        "kk": "Әмиян қазір қосылып жатыр. Қосылу аяқталған бойда кілтті өшіремін.",
    },
    "disconnect_fail": {
        "ru": "⚠️ Не удалось удалить кошелёк с ключом с сервера. Ключ всё ещё там, в базе ничего не изменено. Повторите /disconnect чуть позже или напишите оператору бота.",
        "en": "⚠️ Could not remove the wallet with the key from the server. The key is still there and the database was not changed. Send /disconnect again a bit later or contact the bot operator.",
        "kk": "⚠️ Кілті бар әмиянды серверден өшіру мүмкін болмады. Кілт әлі сонда, дерекқорда ештеңе өзгерген жоқ. /disconnect командасын сәл кейінірек қайталаңыз немесе бот операторына жазыңыз.",
    },
    "disconnect_nothing": {
        "ru": "Ключа просмотра на сервере нет, удалять нечего. Счета и записи о доходах на месте. Удалить и их: /disconnect all",
        "en": "There is no viewing key on the server, nothing to remove. Invoices and income records are in place. To remove them too: /disconnect all",
        "kk": "Серверде қарау кілті жоқ, өшіретін ештеңе жоқ. Шоттар мен табыс жазбалары орнында. Оларды да өшіру: /disconnect all",
    },
    "disconnect_ok": {
        "ru": "🗑 Кошелёк с ключом просмотра удалён с сервера. Сервер больше не следит за платежами по этому ключу.",
        "en": "🗑 The wallet with the viewing key was removed from the server. The server no longer watches payments with that key.",
        "kk": "🗑 Қарау кілті бар әмиян серверден өшірілді. Сервер енді осы кілтпен төлемдерді бақыламайды.",
    },
    "disconnect_closed": {
        "ru": "\nЗакрыто неоплаченных счетов: {count}. Оплату по ним бот уже не увидит.",
        "en": "\nUnpaid invoices closed: {count}. The bot will no longer see payments to them.",
        "kk": "\nЖабылған төленбеген шоттар: {count}. Олар бойынша төлемді бот енді көрмейді.",
    },
    "disconnect_next": {
        "ru": "\nЧтобы снова принимать платежи: /private или /connect.",
        "en": "\nTo accept payments again: /private or /connect.",
        "kk": "\nТөлемдерді қайта қабылдау үшін: /private немесе /connect.",
    },
    "disconnect_private_note": {
        "ru": "\nПриватный режим работает как раньше: ссылка на страницу и адреса для счетов сохранены.",
        "en": "\nPrivate mode works as before: the page link and the invoice addresses are kept.",
        "kk": "\nЖеке режим бұрынғыдай жұмыс істейді: бет сілтемесі мен шоттарға арналған мекенжайлар сақталды.",
    },
    "disconnect_left": {
        "ru": (
            "\n\nЧто осталось:\n"
            "• счета и записи о доходах в базе бота. Удалить их: /disconnect all\n"
            "• ваши старые сообщения на серверах Telegram. Бот их удалить не может, очистите чат сами\n"
            "• резервные копии оператора сервера, если он их делал, и следы на диске сервера, пока их не перезапишут"
        ),
        "en": (
            "\n\nWhat remains:\n"
            "• invoices and income records in the bot's database. To remove them: /disconnect all\n"
            "• your old messages on Telegram's servers. The bot cannot delete them, clear the chat yourself\n"
            "• the server operator's backups, if any were made, and traces on the server disk until they are overwritten"
        ),
        "kk": (
            "\n\nНе қалды:\n"
            "• бот дерекқорындағы шоттар мен табыс жазбалары. Оларды өшіру: /disconnect all\n"
            "• Telegram серверлеріндегі ескі хабарламаларыңыз. Бот оларды өшіре алмайды, чатты өзіңіз тазалаңыз\n"
            "• сервер операторының сақтық көшірмелері (егер жасалған болса) және сервер дискіндегі іздер, олардың үстінен жаңа дерек жазылғанша"
        ),
    },
    "disconnect_all_wallet": {
        "ru": "• кошелёк с ключом просмотра",
        "en": "• the wallet with the viewing key",
        "kk": "• қарау кілті бар әмиян",
    },
    "disconnect_all_no_wallet": {
        "ru": "• ключа просмотра на сервере не было",
        "en": "• there was no viewing key on the server",
        "kk": "• серверде қарау кілті болған жоқ",
    },
    "disconnect_all_ok": {
        "ru": (
            "🗑 Удалено с сервера:\n"
            "{wallet}\n"
            "• счета: {invoices}, платежи: {payments}, адреса для счетов: {addresses}\n"
            "• ссылка на страницу приватного режима, язык и режим\n\n"
            "Бот не может удалить:\n"
            "• вашу переписку на серверах Telegram. Очистите чат сами\n"
            "• резервные копии оператора сервера, если он их делал, и следы на диске сервера, пока их не перезапишут\n"
            "• ключ в вашем браузере. На странице приватного режима нажмите «Забыть ключ на этом устройстве» или очистите данные сайта в браузере"
        ),
        "en": (
            "🗑 Removed from the server:\n"
            "{wallet}\n"
            "• invoices: {invoices}, payments: {payments}, invoice addresses: {addresses}\n"
            "• the private-mode page link, language and mode\n\n"
            "The bot cannot delete:\n"
            "• your chat history on Telegram's servers. Clear the chat yourself\n"
            "• the server operator's backups, if any were made, and traces on the server disk until they are overwritten\n"
            "• the key in your browser. On the private-mode page press “Forget key on this device” or clear the site data in the browser"
        ),
        "kk": (
            "🗑 Серверден өшірілді:\n"
            "{wallet}\n"
            "• шоттар: {invoices}, төлемдер: {payments}, шоттарға арналған мекенжайлар: {addresses}\n"
            "• жеке режим бетінің сілтемесі, тіл және режим\n\n"
            "Бот өшіре алмайды:\n"
            "• Telegram серверлеріндегі хат алмасуыңызды. Чатты өзіңіз тазалаңыз\n"
            "• сервер операторының сақтық көшірмелерін (егер жасалған болса) және сервер дискіндегі іздерді, олардың үстінен жаңа дерек жазылғанша\n"
            "• браузеріңіздегі кілтті. Жеке режим бетінде «Осы құрылғыдағы кілтті ұмыту» батырмасын басыңыз немесе браузерде сайт деректерін тазалаңыз"
        ),
    },
    "report_detection_note": {
        "ru": "\nℹ️ Поступлений по курсу на момент обнаружения, а не на время блока: {count}. В файле они отмечены в колонке rate_basis.",
        "en": "\nℹ️ Payments converted at the rate at detection rather than at block time: {count}. They are marked in the rate_basis column of the file.",
        "kk": "\nℹ️ Блок уақытындағы емес, байқалған сәттегі бағаммен есептелген түсімдер: {count}. Файлда олар rate_basis бағанында белгіленген.",
    },
}

KK: dict[str, str] = {
    "start": (
        "👋 <b>Zeelance</b> — фрилансерге арналған Zcash-тағы жасырын шоттар мен табыс есебі.\n\n"
        "1. Әмиянды <b>қарау кілтімен</b> қосыңыз. Бұл кілтпен кіріс төлемдер көрінеді, бірақ ақшаны жұмсау <b>мүмкін емес</b>.\n"
        "   • /private (ұсынамыз): кілт браузеріңізде қалады. Төлемдерді бет ашық тұрғанда байқайды.\n"
        "   • /connect: кілт бот операторының серверінде сақталады, төлемдерді бот өзі бақылайды. Кілтті серверден өшіру: /disconnect\n"
        "2. Теңгемен шот жазыңыз: <code>/invoice 15000 Кафеге логотип</code>\n"
        "3. Карточканы тапсырыс берушіге жіберіңіз — ол кез келген Zcash әмиянынан төлейді.\n"
        "4. Бот өзі «✅ Төленді» деп жазады.\n"
        "5. Айлық табыс есебі теңгемен: /report, декларация жобасы: /tax\n\n"
        "⚠️ Zcash тестілік желісіндегі прототип (TAZ, нақты құны жоқ). /help — барлық командалар. /lang — тіл"
    ),
    "help": (
        "<b>Командалар</b>\n"
        "/private — жеке режим (ұсынамыз): қарау кілті браузеріңізде қалады\n"
        "/connect &lt;UFVK&gt; [birthday] — әдеттегі режим: қарау кілті оператордың серверінде сақталады\n"
        "/disconnect — кілтті серверден өшіру; /disconnect all — барлық жазбаларды да өшіру\n"
        "/invoice &lt;сома ₸&gt; &lt;сипаттама&gt; — жаңа шот\n"
        "/invoices — соңғы шоттар және олардың күйі\n"
        "/report [ЖЖЖЖ-АА] — айлық табыс (бухгалтерге CSV)\n"
        "/tax [ЖЖЖЖ-H1|H2] — салық декларациясының жобасы\n"
        "/accountant — бухгалтер табысты қалай тексереді\n"
        "/privacy — кім нені көреді\n"
        "/lang — тіл"
    ),
    "lang_set": "Тіл: қазақша 🇰🇿",
    "need_connect": "Алдымен әмиянды қосыңыз.\n/private (ұсынамыз): қарау кілті браузеріңізде қалады.\n/connect: кілт оператордың серверінде сақталады.",
    "connect_usage": (
        "<b>Әдеттегі режим.</b> Қарау кілті бот операторының серверінде сақталады, төлемдерді бот өзі бақылайды. "
        "Сервер операторы осы әмиянның барлық кіріс және шығыс төлемдерін көре алады. Қарау кілтімен ақша жұмсау мүмкін емес.\n\n"
        "Бір хабарламамен жіберіңіз: <code>/connect uviewtest1…</code>\n"
        "Қарау кілтін (UFVK) әмиян баптауларынан экспорттауға болады. Бот хабарламаңызды чаттан бірден өшіруге тырысады. "
        "Кілтті серверден өшіру: /disconnect\n\n"
        "Кілтті серверге бергіңіз келмей ме? Онда /private. Жұмсау кілттерін және seed-фразаны ешқашан жібермеңіз."
    ),
    "connect_bad_key": "Бұл testnet қарау кілтіне ұқсамайды (<code>uviewtest1</code> деп басталуы керек). Жұмсау кілттерін және seed-фразаны <b>ешқашан</b> жібермеңіз.",
    "connect_already": "Әмиян қосылып қойған ✅ Басқа кілтті қосу үшін алдымен осы кілтті өшіріңіз: /disconnect",
    "connect_wait": "Әмиянды қосып жатырмын, бір минутқа дейін…",
    "connect_ok": (
        "✅ Әмиян <b>тек қарау</b> режимінде қосылды.\n"
        "Қарау кілті оператордың серверінде сақталады. Бот кіріс төлемдерді көреді, бірақ ақшаңызды жібере алмайды. "
        "Кілтті серверден өшіру: /disconnect\n"
        "Енді шот жазыңыз: <code>/invoice 15000 Логотип</code>"
    ),
    "connect_fail": "Әмиянды қосу мүмкін болмады: {err}",
    "invoice_usage": "Мысал: <code>/invoice 15000 Кафеге логотип</code> (алдымен теңгемен сома, содан кейін сипаттама)",
    "rate_fail": "ZEC/₸ бағамын алу мүмкін болмады, бір минуттан кейін қайталаңыз.",
    "node_fail": "Zcash желісі қазір қолжетімсіз ({err}). Бір минуттан кейін қайталаңыз.",
    "invoice_card": (
        "🧾 <b>{number} шоты</b>\n"
        "{description}\n\n"
        "Сомасы: <b>{kzt} ₸</b> = <b>{zec} ZEC</b>\n"
        "Бағам: 1 ZEC = {rate} ₸ (CoinGecko, шотта бекітілген)\n"
        "Жарамды мерзімі: {expires} UTC\n\n"
        "QR кодты Zcash әмиянымен сканерлеңіз немесе төмендегі сілтемені ашыңыз. "
        "Сома мен шот нөмірі ішінде бар. Аударым жасырын: блокчейнде сома мен алушы көрінбейді.\n"
        "<i>testnet · TAZ</i>"
    ),
    "invoice_link": "Төлем сілтемесі (көшіру үшін басыңыз):\n<code>{uri}</code>",
    "ev_pending": "⏳ <b>{number}</b>: {zec} ZEC төлемі желіде көрінді, блокты күтудеміз…",
    "ev_paid": "✅ <b>{number} төленді</b>\n{description}\nАлынды: <b>{zec} ZEC</b> (төлем сәтіндегі бағам бойынша ≈ {kzt} ₸)\nБлок: {height}\nТранзакция: <code>{txid}</code>",
    "ev_overpaid": "\n💡 Артық төлем: {extra} ZEC — тапсырыс берушіге қайтаруға болады.",
    "ev_partial": "⚠️ <b>{number} ішінара төленді</b>: {total} ZEC ішінен {zec} ZEC алынды, <b>{missing} ZEC</b> жетпейді.\nТапсырыс беруші сол мекенжайға қосымша төлей алады — бот оны есептейді.",
    "ev_late": "\n⌛ Шот мерзімі өткеннен кейін төленді.",
    "ev_memo": "\nℹ️ Төлем жазбасында шот нөмірі жоқ — шоттың бірегей мекенжайы бойынша есептелді.",
    "ev_orphan": "💰 Шотсыз <b>{zec} ZEC</b> төлем алынды (негізгі мекенжайға). Жазба: {memo}\nТранзакция: <code>{txid}</code>",
    "net_down": "📡 Zcash желісімен байланыс жоқ ({err}). Қайталап жатырмын — төлемдер жоғалмайды, бот оларды байланыс қалпына келгенде көреді.",
    "net_up": "📡 Zcash желісімен байланыс қалпына келді.",
    "no_invoices": "Әзірге шоттар жоқ. Жасаңыз: /invoice 15000 Логотип",
    "invoices_title": "<b>Соңғы шоттар</b>",
    "report_usage": "Пішімі: /report 2026-12",
    "report_empty": "{period} кезеңінде расталған түсімдер жоқ.",
    "report_summary": (
        "📊 <b>{period} табысы</b>\n"
        "Түсімдер: {count}\n"
        "Барлығы: <b>{zec} ZEC ≈ {kzt} ₸</b> (әр түсім сәтіндегі бағам бойынша)\n\n"
        "CSV файлын бухгалтерге беруге немесе декларацияға көшіруге болады. "
        "Әр жолда транзакция нөмірі бар: оны кез келген Zcash әмиянында қарау кілтімен тексеруге болады.\n"
        "🧾 4% мөлшерлемесі бойынша салық бағасы (өзін-өзі жұмыспен қамтыған немесе оңайлатылған ЖК): <b>≈ {tax} ₸</b>\n"
        "<i>Оңайлатылған ЖК мөлшерлемесі 2–6% мәслихатқа байланысты (ҚР СК 2026). Бұл салық кеңесі емес. Декларация жобасы: /tax</i>"
    ),
    "accountant": (
        "🧮 <b>Бухгалтерге</b>\n\n"
        "<b>1-нұсқа — есеп.</b> /report CSV береді: күні, шот, ZEC сомасы, алу сәтіндегі бағам мен теңгедегі сома, транзакция нөмірі. "
        "Бухгалтер тек сіз жіберген нәрсені көреді.\n\n"
        "<b>2-нұсқа — тәуелсіз тексеру.</b> Бухгалтерге табыс әмиянының <b>қарау кілтін</b> (UFVK) беріңіз. "
        "Оны кез келген Zcash әмиянына импорттап, бухгалтер барлық түсімдерді өзі көріп, есеппен салыстырады — ботқа сенбей-ақ.\n\n"
        "⚠️ Қарау кілті осы әмиянның <b>бүкіл</b> тарихын көрсетеді және оны «кері қайтару» мүмкін емес. "
        "Сондықтан жұмыс табысы үшін бөлек әмиян немесе аккаунт ұстаңыз. Қарау кілтімен ақша жұмсауға болмайды."
    ),
    "privacy": (
        "🔒 <b>Кім нені көреді</b>\n"
        "• <b>Блокчейн:</b> жасырын аударым. Сома да, жіберуші де, алушы да, жазба да көрінбейді.\n"
        "• <b>Тапсырыс беруші:</b> өз шотының мекенжайын, сомасын және сипаттамасын. Әр шоттың өз мекенжайы бар, басқа төлемдеріңізді ол көрмейді.\n"
        "• <b>Telegram:</b> ботпен бүкіл хат алмасуды: шоттарды, төлем туралы хабарламаларды, есептерді. "
        "Әдеттегі режимде кілт бар хабарламаны да көреді: бот оны чаттан өшіруге тырысады, бірақ ол Telegram арқылы өтіп үлгерді. "
        "Жеке режимде: бетке апаратын сілтемені. Сілтемеде кілт жоқ. "
        "Оны кәдімгі браузерде ашыңыз: Telegram ішіндегі браузер нені көретінін біз тексерген жоқпыз.\n\n"
        "<b>Әдеттегі режим (/connect)</b>\n"
        "• <b>Бот операторының сервері</b> қарау кілтін әмиян файлдарында ашық мәтін күйінде сақтайды. "
        "Бұл кілтпен әмиянның бүкіл тарихы көрінеді: кіріс және шығыс төлемдер, сомалар, жазбалар. "
        "Онымен ақша жұмсау мүмкін емес. Кілтті серверден өшіру: /disconnect\n"
        "• <b>Блоктар сервері (zec.rocks)</b> боттың IP мекенжайын, синхрондау уақытын және бот одан жүктейтін "
        "әмияныңыздың транзакция нөмірлерін көреді. Сомаларды, мекенжайларды және жазбаларды көрмейді.\n\n"
        "<b>Жеке режим (/private)</b>\n"
        "• <b>Қарау кілті</b> браузеріңізде ашық мәтін күйінде сақталады. Серверге жіберілмейді.\n"
        "• <b>Бот операторының сервері</b> шоттарыңызды және олар бойынша төлемдерді (транзакция нөмірі, сома, блок), "
        "IP мекенжайыңызды және бет ашық тұрған уақытты көреді. Әмиянның басқа төлемдерін көрмейді.\n"
        "• <b>Бетті оператордың сервері береді.</b> Бетті беретін тарап (оператор, серверді бұзған адам, сервер алдындағы прокси) "
        "беттің кодын ауыстырып, кілтті алып қоя алады.\n"
        "• <b>Бот өзі нені тексереді:</b> транзакция блокта бар, уақыт блоктан алынады, төлем растауларды күтеді. "
        "Сома мен алушыны бот беттің айтуы бойынша қабылдайды.\n"
        "• <b>Блоктар сервері (zec.rocks)</b> боттың IP мекенжайын және ол сұрайтын блок нөмірлерін көреді. Сіздің IP мекенжайыңызды көрмейді.\n"
        "• <b>Сілтеме</b> бетті оны білетін кез келген адамға ашады. Сілтеме басқаларға түссе, /private жіберіңіз: "
        "бот жаңасын береді, ескісі жұмысын тоқтатады.\n\n"
        "Олардың ешқайсысы ақшаңызды жұмсай алмайды: қарау кілті бұған мүмкіндік бермейді.\n"
        "Теңгедегі баға — бағам бойынша қайта есептеу, теңгемен есеп айырысу емес."
    ),
}
