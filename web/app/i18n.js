// Тексты страницы на русском, казахском и английском. Язык приходит из ссылки бота (#…&lang=ru).

export const LANGS = ['ru', 'kk', 'en'];
export const LOCALES = { ru: 'ru-RU', kk: 'kk-KZ', en: 'en-GB' };

const T = {
  brand_sub: { ru: 'Приватный режим', kk: 'Жеке режим', en: 'Private mode' },
  net_test: { ru: 'тестовая сеть', kk: 'тест желісі', en: 'testnet' },
  net_main: { ru: 'основная сеть', kk: 'негізгі желі', en: 'mainnet' },
  lang_label: { ru: 'Язык', kk: 'Тіл', en: 'Language' },
  loading: { ru: 'Загрузка…', kk: 'Жүктелуде…', en: 'Loading…' },
  noscript: {
    ru: 'Для работы страницы нужен JavaScript.',
    kk: 'Бет жұмыс істеуі үшін JavaScript қажет.',
    en: 'This page needs JavaScript.',
  },

  // --- нет ссылки ---
  intro_title: { ru: 'Ключ остаётся у вас', kk: 'Кілт өзіңізде қалады', en: 'Your key stays with you' },
  intro_text: {
    ru: 'Эта страница сама находит оплаты по вашим счетам. Ключ просмотра хранится только в этом браузере. Боту уходят адреса для новых счетов и найденные оплаты по ним.',
    kk: 'Бұл бет шоттарыңыз бойынша төлемдерді өзі табады. Қарау кілті тек осы браузерде сақталады. Ботқа жаңа шоттарға арналған мекенжайлар мен солар бойынша табылған төлемдер жіберіледі.',
    en: 'This page finds payments to your invoices by itself. The viewing key is kept only in this browser. The bot receives addresses for new invoices and the payments found to them.',
  },
  intro_how: { ru: 'Как начать', kk: 'Қалай бастау керек', en: 'How to start' },
  intro_step1: { ru: 'Откройте бота Zeelance в Telegram.', kk: 'Telegram-да Zeelance ботын ашыңыз.', en: 'Open the Zeelance bot in Telegram.' },
  intro_step2: { ru: 'Отправьте команду /private.', kk: '/private командасын жіберіңіз.', en: 'Send the /private command.' },
  intro_step3: {
    ru: 'Откройте ссылку из ответа в этом браузере.',
    kk: 'Жауаптағы сілтемені осы браузерде ашыңыз.',
    en: 'Open the link from the reply in this browser.',
  },
  forgot_done: {
    ru: 'Ключ удалён с этого устройства.',
    kk: 'Кілт осы құрылғыдан өшірілді.',
    en: 'The key was removed from this device.',
  },

  // --- ссылка устарела ---
  expired_title: { ru: 'Ссылка больше не действует', kk: 'Сілтеме енді жарамсыз', en: 'This link no longer works' },
  expired_text: {
    ru: 'Отправьте боту /private и откройте новую ссылку в этом браузере.',
    kk: 'Ботқа /private жіберіп, жаңа сілтемені осы браузерде ашыңыз.',
    en: 'Send /private to the bot and open the new link in this browser.',
  },
  expired_key_kept: {
    ru: 'Ключ просмотра на этом устройстве сохранён: вводить его заново не придётся.',
    kk: 'Қарау кілті осы құрылғыда сақталған: оны қайта енгізудің қажеті жоқ.',
    en: 'The viewing key is still saved on this device, you will not need to enter it again.',
  },

  link_stale: {
    ru: 'Эта ссылка устарела. Страница работает по прежней.',
    kk: 'Бұл сілтеме ескірген. Бет бұрынғы сілтемемен жұмыс істеп тұр.',
    en: 'That link is out of date. The page keeps using the previous one.',
  },

  // --- ссылка от другого аккаунта ---
  switch_title: { ru: 'Ссылка от другого аккаунта', kk: 'Сілтеме басқа аккаунттан', en: 'This link is from another account' },
  switch_text: {
    ru: 'Эта ссылка выдана другому аккаунту Telegram. Если продолжить, ключ просмотра и ход проверки, сохранённые в этом браузере, будут удалены.',
    kk: 'Бұл сілтеме басқа Telegram аккаунтына берілген. Жалғастырсаңыз, осы браузерде сақталған қарау кілті мен тексеру барысы өшіріледі.',
    en: 'This link was issued to another Telegram account. If you continue, the viewing key and the scan progress saved in this browser will be removed.',
  },
  switch_yes: { ru: 'Удалить ключ и продолжить', kk: 'Кілтті өшіріп, жалғастыру', en: 'Remove the key and continue' },
  switch_no: { ru: 'Отмена, оставить как есть', kk: 'Болдырмау, сол күйінде қалдыру', en: 'Cancel, keep things as they are' },

  // --- ошибки запуска ---
  offline_title: { ru: 'Нет связи с сервером', kk: 'Сервермен байланыс жоқ', en: 'Cannot reach the server' },
  offline_text: {
    ru: 'Проверьте интернет и попробуйте ещё раз.',
    kk: 'Интернетті тексеріп, қайталап көріңіз.',
    en: 'Check your connection and try again.',
  },
  retry: { ru: 'Повторить', kk: 'Қайталау', en: 'Try again' },
  unsupported_title: { ru: 'Браузер не подходит', kk: 'Браузер сәйкес келмейді', en: 'This browser is not supported' },
  unsupported_text: {
    ru: 'Странице нужны WebAssembly и Web Workers. Обновите браузер или откройте ссылку в другом.',
    kk: 'Бетке WebAssembly мен Web Workers қажет. Браузерді жаңартыңыз немесе сілтемені басқа браузерде ашыңыз.',
    en: 'The page needs WebAssembly and Web Workers. Update the browser or open the link in another one.',
  },

  // --- ввод ключа ---
  key_title: { ru: 'Вставьте ключ просмотра', kk: 'Қарау кілтін қойыңыз', en: 'Paste your viewing key' },
  key_text: {
    ru: 'Экспортируйте его в настройках кошелька Zcash. В этой сети он начинается с {prefix}.',
    kk: 'Оны Zcash әмиянының баптауларынан экспорттаңыз. Бұл желіде ол {prefix} деп басталады.',
    en: 'Export it from your Zcash wallet settings. On this network it starts with {prefix}.',
  },
  key_label: { ru: 'Ключ просмотра (UFVK)', kk: 'Қарау кілті (UFVK)', en: 'Viewing key (UFVK)' },
  key_submit: { ru: 'Подключить', kk: 'Қосу', en: 'Connect' },
  key_checking: { ru: 'Проверяю ключ…', kk: 'Кілтті тексеріп жатырмын…', en: 'Checking the key…' },
  stays_title: { ru: 'Что остаётся на устройстве', kk: 'Құрылғыда не қалады', en: 'What stays on this device' },
  stays_1: {
    ru: 'Ключ просмотра хранится только в этом браузере и никуда не отправляется.',
    kk: 'Қарау кілті тек осы браузерде сақталады және ешқайда жіберілмейді.',
    en: 'The viewing key is stored only in this browser and is never sent anywhere.',
  },
  stays_2: {
    ru: 'Боту уходят только адреса для новых счетов и оплаты по счетам, выставленным через бота.',
    kk: 'Ботқа тек жаңа шоттарға арналған мекенжайлар мен бот арқылы жазылған шоттар бойынша төлемдер жіберіледі.',
    en: 'The bot receives only addresses for new invoices and payments to invoices issued through the bot.',
  },
  stays_3: {
    ru: 'Ключом просмотра нельзя потратить деньги. Seed-фразу и ключи для трат сюда не вводите.',
    kk: 'Қарау кілтімен ақша жұмсау мүмкін емес. Seed-фразаны және жұмсау кілттерін мұнда енгізбеңіз.',
    en: 'A viewing key cannot spend funds. Never enter a seed phrase or a spending key here.',
  },
  err_key_empty: { ru: 'Вставьте ключ просмотра.', kk: 'Қарау кілтін қойыңыз.', en: 'Paste the viewing key.' },
  err_secret: {
    ru: 'Это похоже на seed-фразу или ключ для трат. Не вводите их ни на каких сайтах. Страница ничего не сохранила и не отправила.',
    kk: 'Бұл seed-фразаға немесе жұмсау кілтіне ұқсайды. Оларды ешбір сайтқа енгізбеңіз. Бет ештеңе сақтаған жоқ және жіберген жоқ.',
    en: 'This looks like a seed phrase or a spending key. Never enter those on any website. The page saved and sent nothing.',
  },
  err_not_ufvk: {
    ru: 'Это не ключ просмотра для этой сети. Он должен начинаться с {prefix}.',
    kk: 'Бұл осы желіге арналған қарау кілті емес. Ол {prefix} деп басталуы керек.',
    en: 'This is not a viewing key for this network. It should start with {prefix}.',
  },
  err_key_invalid: {
    ru: 'Ключ не прошёл проверку. Скопируйте его из кошелька целиком.',
    kk: 'Кілт тексеруден өтпеді. Оны әмияннан толық көшіріңіз.',
    en: 'The key did not pass the check. Copy it from the wallet in full.',
  },

  // --- подключено ---
  keep_open_title: { ru: 'Не закрывайте эту страницу', kk: 'Бұл бетті жаппаңыз', en: 'Keep this page open' },
  keep_open_text: {
    ru: 'Оплаты замечаются, только пока она открыта. Откроете позже — страница проверит пропущенные блоки.',
    kk: 'Төлемдер бет ашық тұрғанда ғана байқалады. Кейін ашсаңыз, бет өткізіп алған блоктарды тексереді.',
    en: 'Payments are noticed only while it is open. Open it later and it will check the blocks it missed.',
  },
  scan_title: { ru: 'Проверка блоков', kk: 'Блоктарды тексеру', en: 'Block scan' },
  scan_label: { ru: 'Проверен блок', kk: 'Тексерілген блок', en: 'Scanned block' },
  scan_of: { ru: 'из {tip}', kk: '/ {tip}', en: 'of {tip}' },
  st_starting: { ru: 'Запуск', kk: 'Іске қосылуда', en: 'Starting' },
  st_scanning: { ru: 'Проверяю блоки', kk: 'Тексеріп жатырмын', en: 'Scanning' },
  st_synced: { ru: 'Актуально', kk: 'Өзекті', en: 'Up to date' },
  st_offline: { ru: 'Нет связи, повторю', kk: 'Байланыс жоқ, қайталаймын', en: 'Offline, will retry' },
  st_other_tab: { ru: 'Открыто в другой вкладке', kk: 'Басқа қойындыда ашық', en: 'Open in another tab' },
  st_restarting: { ru: 'Перезапуск', kk: 'Қайта іске қосылуда', en: 'Restarting' },
  st_failed: { ru: 'Остановлено', kk: 'Тоқтатылды', en: 'Stopped' },
  last_check: { ru: 'Последняя проверка', kk: 'Соңғы тексеру', en: 'Last check' },
  free_label: { ru: 'Свободных адресов для счетов', kk: 'Шоттарға арналған бос мекенжайлар', en: 'Free invoice addresses' },
  err_node: {
    ru: 'Сеть Zcash сейчас не отвечает. Страница повторит попытку сама.',
    kk: 'Zcash желісі қазір жауап бермейді. Бет өзі қайталап көреді.',
    en: 'The Zcash network is not responding. The page will retry on its own.',
  },
  err_generic: {
    ru: 'Проверка не удалась. Страница повторит попытку сама.',
    kk: 'Тексеру сәтсіз аяқталды. Бет өзі қайталап көреді.',
    en: 'The check failed. The page will retry on its own.',
  },

  err_trap_retry: {
    ru: 'Модуль проверки остановился с ошибкой. Страница перезапустит его сама.',
    kk: 'Тексеру модулі қатемен тоқтады. Бет оны өзі қайта іске қосады.',
    en: 'The scanning module stopped with an error. The page will restart it on its own.',
  },
  err_trap: {
    ru: 'Модуль проверки несколько раз подряд остановился с ошибкой. Обновите страницу. Если не поможет, откройте ссылку в другом браузере.',
    kk: 'Тексеру модулі бірнеше рет қатарынан қатемен тоқтады. Бетті жаңартыңыз. Көмектеспесе, сілтемені басқа браузерде ашыңыз.',
    en: 'The scanning module stopped with an error several times in a row. Reload the page. If that does not help, open the link in another browser.',
  },

  inv_title: { ru: 'Счета', kk: 'Шоттар', en: 'Invoices' },
  inv_empty: {
    ru: 'Счетов пока нет. Выставьте счёт в боте: /invoice 15000 Логотип',
    kk: 'Әзірге шоттар жоқ. Ботта шот жазыңыз: /invoice 15000 Логотип',
    en: 'No invoices yet. Issue one in the bot: /invoice 15000 Logo',
  },
  chip_open: { ru: 'ждёт оплаты', kk: 'төлем күтуде', en: 'open' },
  chip_pending: { ru: 'ждём блок', kk: 'блок күтуде', en: 'pending' },
  chip_paid: { ru: 'оплачен', kk: 'төленді', en: 'paid' },
  chip_overpaid: { ru: 'переплата', kk: 'артық төленді', en: 'overpaid' },
  chip_partial: { ru: 'частично', kk: 'ішінара', en: 'partial' },
  chip_late: { ru: 'после срока', kk: 'мерзімінен кейін', en: 'paid late' },
  chip_expired: { ru: 'срок истёк', kk: 'мерзімі өтті', en: 'expired' },
  chip_confirming: { ru: 'подтверждается', kk: 'расталуда', en: 'confirming' },
  inv_confirming: {
    ru: 'найдено {zat} ZEC, подтверждений: {have} из {need}',
    kk: '{zat} ZEC табылды, растау: {have}/{need}',
    en: 'seen {zat} ZEC, {have} of {need} confirmations',
  },
  inv_confirming_wait: {
    ru: 'найдено {zat} ZEC, ждём подтверждений',
    kk: '{zat} ZEC табылды, растау күтілуде',
    en: 'seen {zat} ZEC, waiting for confirmations',
  },
  inv_received: { ru: 'получено {paid} из {total} ZEC', kk: '{total} ZEC ішінен {paid} алынды', en: 'received {paid} of {total} ZEC' },

  pay_title: { ru: 'Оплаты за этот сеанс', kk: 'Осы сеанстағы төлемдер', en: 'Payments this session' },
  pay_empty: {
    ru: 'Пока ничего. Новые оплаты появятся здесь.',
    kk: 'Әзірге ештеңе жоқ. Жаңа төлемдер осында пайда болады.',
    en: 'Nothing yet. New payments will appear here.',
  },
  pay_block: { ru: 'блок {height}', kk: '{height}-блок', en: 'block {height}' },
  pay_no_invoice: { ru: 'без счёта', kk: 'шотсыз', en: 'no invoice' },
  res_recorded: { ru: 'засчитана', kk: 'есептелді', en: 'recorded' },
  res_duplicate: { ru: 'уже учтена', kk: 'бұрын есептелген', en: 'already counted' },
  res_rejected: { ru: 'не принята', kk: 'қабылданбады', en: 'not accepted' },
  res_ignored: { ru: 'пропущена', kk: 'есепке алынбады', en: 'skipped' },
  res_confirming: { ru: 'подтверждается: {have} из {need}', kk: 'расталуда: {have}/{need}', en: 'confirming: {have} of {need}' },
  res_dropped: { ru: 'выпала из цепочки', kk: 'тізбектен түсіп қалды', en: 'dropped from the chain' },
  res_retry: { ru: 'повторю позже', kk: 'кейін қайталаймын', en: 'will retry' },

  forget_btn: { ru: 'Забыть ключ на этом устройстве', kk: 'Осы құрылғыдағы кілтті ұмыту', en: 'Forget key on this device' },
  forget_text: {
    ru: 'Удалит из этого браузера ключ просмотра, ссылку и ход проверки. Счета и записи о доходах в боте останутся.',
    kk: 'Осы браузерден қарау кілтін, сілтемені және тексеру барысын өшіреді. Боттағы шоттар мен табыс жазбалары сақталады.',
    en: 'Removes the viewing key, the link and the scan progress from this browser. Invoices and income records in the bot stay.',
  },
  forget_confirm: { ru: 'Удалить ключ с этого устройства?', kk: 'Кілт осы құрылғыдан өшірілсін бе?', en: 'Remove the key from this device?' },
  forget_yes: { ru: 'Удалить', kk: 'Өшіру', en: 'Remove' },
  forget_no: { ru: 'Отмена', kk: 'Болдырмау', en: 'Cancel' },
};

export function pickLang(...candidates) {
  for (const c of candidates) {
    const code = String(c || '').slice(0, 2).toLowerCase();
    if (LANGS.includes(code)) return code;
  }
  return 'ru';
}

export function t(key, lang, vars) {
  const entry = T[key];
  let text = entry ? entry[lang] || entry.ru : key;
  if (vars) for (const [name, value] of Object.entries(vars)) text = text.split(`{${name}}`).join(String(value));
  return text;
}

export const KEYS = Object.keys(T);
export const hasAllLanguages = () => KEYS.every((k) => LANGS.every((l) => typeof T[k][l] === 'string' && T[k][l].length > 0));
