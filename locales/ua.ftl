# Ukrainian strings. Keep the message keys identical to en.ftl
# (tests/test_i18n.py checks this).
# Ukrainian CLDR categories: one (1, 21), few (2-4, 22), many (0, 5-20),
# other (fractions, 1.5). All four must be covered where a count appears.

books-count = { $count ->
    [one] { $count } книжка
    [few] { $count } книжки
    [many] { $count } книжок
   *[other] { $count } книжки
}

start-greeting = Вітаємо в книжковому клубі! Відкрийте застосунок, щоб побачити, що ми читаємо і як далеко кожна дійшла.
start-open-app = Відкрити застосунок
bot-command-start = Відкрити застосунок
bot-command-help = Як працює застосунок

app-title = Книжковий клуб

session-loading = Завантаження…
session-retry = Спробувати ще раз
session-invalid-title = Не вдалося підтвердити, хто ви
session-invalid-body = Закрийте застосунок і відкрийте його знову з Telegram.
session-failed-title = Щось пішло не так
session-failed-body = Не вдалося зв'язатися з клубом. Перевірте з'єднання і спробуйте ще раз.

language-en = English
language-ua = Українська

chooser-title = Обери клуб
chooser-empty-title = Ще немає клубів
chooser-empty-body-create = Відкрий посилання-запрошення від адміністраторки клубу або створи власний клуб нижче.
chooser-create = Створити клуб
chooser-create-hint = Почати новий клуб і запрошувати учасниць посиланням
chooser-join-error = Це посилання-запрошення недійсне або вже застаріле.

club-create-title = Новий клуб
club-create-back = Назад
club-create-name = Назва клубу
club-create-name-placeholder = Книжковий клуб
club-create-language = Мова
club-create-timezone = Часовий пояс
club-create-timezone-hint = Обери один із підтримуваних часових поясів.
club-create-submit = Створити клуб
club-create-submitting = Створюємо…
club-create-error-forbidden = Ти не можеш створювати клуби.
club-create-error-invalid = Перевір назву і часовий пояс та спробуй ще раз.
club-create-error-generic = Не вдалося створити клуб. Перевір з'єднання і спробуй ще раз.

more-title = Ще
more-settings-label = налаштування
more-user-settings = Профіль і налаштування
more-user-settings-hint = ім'я, мова і часовий пояс
more-admin-label = адміністраторкам
more-admin-badge = тільки для вас
more-new-reading = Нове читання
more-new-reading-hint = додати книжку й призначити дати

club-settings-title = Налаштування клубу
club-settings-back = Назад
club-settings-loading = Завантаження…
club-settings-load-failed = Не вдалося завантажити налаштування клубу. Перевір з'єднання і спробуй ще раз.
club-settings-details = дані клубу
club-settings-name = Назва клубу
club-settings-language = Мова
club-settings-timezone = Часовий пояс
club-settings-save = Зберегти зміни
club-settings-saving = Зберігаємо…
club-settings-saved = Збережено
club-settings-save-invalid = Перевір назву і часовий пояс та спробуй ще раз.
club-settings-save-forbidden = У тебе більше немає прав адміністраторки цього клубу.
club-settings-save-generic = Не вдалося зберегти. Перевір з'єднання і спробуй ще раз.
club-settings-invite = запросити учасниць
club-settings-invite-link = Посилання-запрошення
club-settings-invite-hint = Будь-хто з цим посиланням може долучитися до клубу.
club-settings-invite-copy = Скопіювати посилання
club-settings-invite-copied = Скопійовано
club-settings-invite-copy-failed = Не вдалося скопіювати. Виділи посилання і скопіюй його самостійно.
club-settings-invite-code-only = Посилання зараз недоступне. Поділись цим кодом-запрошенням: { $code }
club-settings-group = Група в Telegram
club-settings-group-linked = Прив'язано до «{ $title }»
club-settings-group-linked-missing-title = Прив'язано до групи, але бота зараз у ній немає.
club-settings-group-removed = Бота зараз немає в прив'язаній групі. Додай його назад, щоб відновити анонси.
club-settings-group-unlinked = Групу ще не прив'язано. Прив'яжи групу, де є бот, щоб публікувати там анонси.
club-settings-group-link = Прив'язати групу
club-settings-group-unlink = Відв'язати групу
club-settings-group-unlinking = Відв'язуємо…
club-settings-group-link-failed = Не вдалося оновити прив'язку групи. Спробуй ще раз.
club-settings-group-link-forbidden = Ти не адмініструєш цю групу в Telegram.
club-settings-group-link-missing = Бота більше немає в цій групі. Додай його до групи і спробуй ще раз.
club-settings-group-link-taken = Ця група вже прив'язана до іншого клубу.

link-group-title = Прив'язати групу
link-group-back = Назад
link-group-loading = Завантаження…
link-group-load-failed = Не вдалося завантажити твої групи. Перевір з'єднання і спробуй ще раз.
link-group-empty-title = Немає груп для прив'язки
link-group-empty-body = Додай бота до групи в Telegram, де ти адміністраторка, а потім повернися сюди.
link-group-refresh = Оновити
link-group-choose-hint = Обери групу, яку ти адмініструєш і до якої додано бота.
link-group-linking = Прив'язуємо…

reading-announcement-title = 📖 Нове читання: { $title }
reading-announcement-author = автор: { $author }
reading-announcement-group = Група: { $group }
reading-announcement-window = Читаємо з { $start } до { $end }
reading-announcement-discussion = Обговорення: { $when }
reading-announcement-open = Відкрити в застосунку

new-reading-title = Нове читання
new-reading-cover = обкладинка
new-reading-cover-file = Обрати зображення
new-reading-cover-file-hint = З галереї або з камери. JPG або PNG, бажано 600×900.
new-reading-cover-file-picked = Обрано: { $name }
new-reading-cover-or = або встав посилання, зображення підтягну сама
new-reading-cover-url = Посилання на обкладинку
new-reading-book = книжка
new-reading-book-title = Назва книжки
new-reading-author = Автор
new-reading-pages = Сторінок
new-reading-when = коли читаємо
new-reading-starts = З
new-reading-ends = По
new-reading-window-order = Читання не може закінчитися раніше, ніж почнеться.
new-reading-discussion = обговорення
new-reading-discussion-date = Дата обговорення
new-reading-discussion-time = Час обговорення
new-reading-discussion-zone = Час за поясом клубу: { $zone }. Залиште обидва поля порожніми, якщо ще не визначено.
new-reading-audience = для кого
new-reading-everyone = Уся спільнота
new-reading-group = Окрема група
new-reading-group-label = Назва групи
new-reading-submit = Опублікувати читання
new-reading-submitting = Публікуємо…
new-reading-admins-only = Створювати читання можуть лише адміністраторки
new-reading-error-generic = Не вдалося опублікувати читання. Перевірте з'єднання і спробуйте ще раз.
new-reading-error-forbidden = У тебе немає на це прав. Закрий застосунок і відкрий його знову з чату клубу.
new-reading-error-missing = Клуб не знайшов такої книжки. Перевір форму і спробуй ще раз.
new-reading-error-too-large = Зображення завелике. Обери менше.
new-reading-error-invalid = Клуб не зміг прийняти форму. Перевір обкладинку, дати й числа та спробуй ще раз.
new-reading-error-refused = Клуб не зміг це прийняти. Спробуй ще раз за хвилину.
new-reading-done = Читання опубліковано
new-reading-back = Назад
new-reading-pages-invalid = Кількість сторінок має бути цілим числом, від 1.
new-reading-cover-too-large = Це зображення завелике. Ліміт: { $limit } МБ.

tab-reading = Читаю
tab-club = Клуб
tab-more = Ще

club-tab-settings = Налаштування клубу
club-tab-settings-hint = посилання-запрошення, група, мова і часовий пояс
club-tab-empty-title = Життя клубу скоро з'явиться
club-tab-empty-body = Обговорення і книжки клубу з'являться тут пізніше.

club-switcher-open = Змінити клуб
club-switcher-title = Твої клуби
club-switcher-close = Закрити
club-switcher-error = Не вдалося змінити клуб. Спробуй ще раз.

user-settings-title = Профіль і налаштування
user-settings-back = Назад
user-settings-language = Мова
user-settings-timezone = Часовий пояс
user-settings-save = Зберегти зміни
user-settings-saving = Зберігаємо…
user-settings-saved = Збережено
user-settings-save-invalid = Перевір ім'я і часовий пояс та спробуй ще раз.
user-settings-save-generic = Не вдалося зберегти. Перевір з'єднання і спробуй ще раз.
user-settings-club = клуб
user-settings-change-club = Обрати інший клуб
user-settings-change-club-hint = Повернутися до списку своїх клубів або створити новий.

reading-title = Читаю
reading-loading = Завантаження…
reading-load-failed = Не вдалося завантажити, що читає клуб. Перевір з'єднання й спробуй ще раз.
reading-empty-title = Зараз нічого не читаємо
reading-empty-body = Коли адміністраторка розпочне читання, воно з'явиться тут.
reading-banner = зараз читаємо разом
reading-banner-parallel = паралельне читання
reading-banner-planned = починаємо { $start }
reading-group = група «{ $group }»
reading-window = { $start } – { $end }
reading-discussion = обговорення { $when }
reading-percent = { $pct }%
reading-page-of = сторінка { $page } з { $pages }
reading-not-started = Ти ще не позначила жодної сторінки
reading-you = Ти
reading-you-short = ти
reading-you-initial = Я
reading-club-pace = клуб на { $pct }%
reading-club-not-started = ще ніхто не почав
reading-log-page = Я на сторінці…
reading-log-percent = Скільки я прочитала…
reading-readers-title = Читають разом з тобою
reading-readers-count = { $count ->
    [one] { $count } читачка
    [few] { $count } читачки
    [many] { $count } читачок
   *[other] { $count } читачки
}
reading-readers-more = ще { $count } →
reading-reader-no-progress = щойно почала
reading-not-joined = Ти ще не долучилась
reading-join = Долучитись
reading-joining = Долучаємо…
reading-error-closed = Це читання вже закрите, або ти в ньому не береш участі. Список оновлено.
reading-error-missing = Цього читання вже немає. Список оновлено.
reading-error-generic = Не вдалося зберегти. Перевір з'єднання й спробуй ще раз.
reading-stale = Не вдалося оновити. Те, що ти бачиш, може бути застарілим.

reading-sheet-title-page = На якій ти сторінці?
reading-sheet-title-percent = Скільки ти прочитала?
reading-sheet-page-label = Сторінка
reading-sheet-percent-label = Відсоток
reading-sheet-save = Зберегти
reading-sheet-saving = Зберігаємо…
reading-sheet-close = Закрити
reading-sheet-invalid-page = Введи ціле число сторінки від 1 до { $pages }.
reading-sheet-invalid-percent = Введи ціле число від 1 до 100.

app-crashed-title = Щось пішло не так
app-crashed-body = У застосунку виникла проблема. Перезавантаж його, щоб продовжити.
app-crashed-reload = Перезавантажити

tab-shelf = Полиця
tab-notes = Думки

date-picker-placeholder = Обери дату
date-picker-close = Закрити
date-picker-previous-month = Попередній місяць
date-picker-next-month = Наступний місяць
date-picker-today = Сьогодні
date-picker-clear = Очистити
time-picker-placeholder = Обери час
time-picker-hour = Година
time-picker-minute = Хвилина
time-picker-done = Готово

shelf-title = Твоя полиця
shelf-loading = Завантажуємо полицю…
shelf-load-failed = Не вдалося завантажити полицю. Перевір з'єднання й спробуй ще раз.
shelf-retry = Спробувати ще раз
shelf-stats-load-failed = Не вдалося завантажити рік у цифрах.
shelf-year-label = Рік
shelf-stat-books = { $count ->
    [one] книжка
    [few] книжки
    [many] книжок
   *[other] книжки
}
shelf-stat-pages = { $count ->
    [one] сторінка
    [few] сторінки
    [many] сторінок
   *[other] сторінки
}
shelf-stat-discussions = { $count ->
    [one] обговорення
    [few] обговорення
    [many] обговорень
   *[other] обговорення
}
shelf-status-read = Прочитано
shelf-status-reading = Читаю
shelf-status-own = Є просто
shelf-status-label = Статус на полиці
shelf-search-label = Пошук за назвою або автором
shelf-search-placeholder = Знайти книжку
shelf-view-label = Вигляд
shelf-view-grid = Обкладинки
shelf-view-list = Список
shelf-add = Додати книжку
shelf-empty-title = Тут ще порожньо
shelf-empty-body = Додай книжку, яку прочитала, читаєш або просто маєш.
shelf-empty-filtered = За цим пошуком книжок немає.
shelf-year-title = Рік у цифрах
shelf-chart-label = Книжки, прочитані за місяцями
shelf-year-empty = За { $year } рік ще немає прочитаних книжок.
shelf-books-count = { $count ->
    [one] { $count } книжка
    [few] { $count } книжки
    [many] { $count } книжок
   *[other] { $count } книжки
}
shelf-year-best = Найактивніший місяць — { $month }, { $books }
shelf-open-edit = Редагувати { $title }
shelf-finished-date = Завершено { $date }
shelf-finished-on = Завершено
shelf-finished-placeholder = Обери дату завершення
shelf-add-title = Додати книжку
shelf-edit-title = Редагувати книжку
shelf-close = Закрити
shelf-title-field = Назва
shelf-title-placeholder = Назва книжки
shelf-author = Автор
shelf-author-placeholder = Автор
shelf-pages = Сторінок
shelf-pages-placeholder = Сторінок
shelf-pages-invalid = Кількість сторінок має бути цілим числом, від 1.
shelf-rating = Оцінка
shelf-rating-value = { $n } з 5 поцілунків
shelf-rating-clear = Без оцінки
shelf-save = Зберегти
shelf-saving = Зберігаємо…
shelf-delete = Прибрати з полиці
shelf-deleting = Прибираємо…
shelf-error-generic = Не вдалося зберегти книжку. Перевір з'єднання й спробуй ще раз.
shelf-error-forbidden = Ця книжка належить клубному читанню; її дані можна змінити лише з читанням.
shelf-error-missing = Цієї книжки більше немає на твоїй полиці.
shelf-error-too-large = Це зображення завелике. Обери менше.
shelf-error-invalid = Перевір форму й спробуй ще раз.
shelf-error-refused = Клуб не зміг це прийняти. Спробуй ще раз за хвилину.
shelf-pagination-prev = Назад
shelf-pagination-next = Далі
shelf-pagination-info = Сторінка { $page } з { $pages }

notes-title = Думки
notes-add = + Додати
notes-add-aria = Додати думку
notes-loading = Завантажуємо думки…
notes-load-failed = Не вдалося завантажити думки. Перевір з'єднання й спробуй ще раз.
notes-retry = Спробувати ще раз
notes-empty-title = Ще немає думок
notes-empty-body = Обери книжку, яку читаєш або тримаєш на полиці, щоб написати першу думку.
notes-pick-book = Обери книжку
notes-no-thoughts = Тут ще немає думок.
notes-change-book = Змінити книжку
notes-picker-title = Обери книжку
notes-picker-close = Закрити
notes-current-section = Зараз читаємо
notes-shelf-section = На твоїй полиці
notes-count = { $count ->
    [one] { $count } думка
    [few] { $count } думки
    [many] { $count } думок
   *[other] { $count } думки
}
notes-scope-label = Чиї думки показувати
notes-scope-mine = Тільки мої
notes-scope-all = Усі думки
notes-mine = Ти
notes-anchor-page = стор. { $page }
notes-anchor-percent = { $pct }%
notes-private = лише для тебе 🔒
notes-edit = Редагувати
notes-edit-aria = Редагувати думку
notes-delete = Видалити
notes-delete-aria = Видалити думку
notes-locked-title = Далі — спойлери 🙈
notes-locked-pages = { $count ->
    [one] { $count } думка зі сторінок { $from }–{ $to } відкриється, коли ти до них дочитаєш
    [few] { $count } думки зі сторінок { $from }–{ $to } відкриються, коли ти до них дочитаєш
    [many] { $count } думок зі сторінок { $from }–{ $to } відкриються, коли ти до них дочитаєш
   *[other] { $count } думки зі сторінок { $from }–{ $to } відкриються, коли ти до них дочитаєш
}
notes-locked-percent = { $count ->
    [one] { $count } думка з { $from }%–{ $to }% відкриється, коли ти до неї дочитаєш
    [few] { $count } думки з { $from }%–{ $to }% відкриються, коли ти до них дочитаєш
    [many] { $count } думок з { $from }%–{ $to }% відкриються, коли ти до них дочитаєш
   *[other] { $count } думки з { $from }%–{ $to }% відкриються, коли ти до них дочитаєш
}
notes-history-open = Минулі читання
notes-history-title = Минулі читання
notes-history-back = Назад
notes-editor-add-title = Нова думка
notes-editor-edit-title = Редагувати думку
notes-editor-close = Закрити
notes-editor-anchor-label = Де саме в книжці?
notes-unit-label = Одиниця позиції
notes-unit-page = Сторінка
notes-unit-percent = Відсоток
notes-field-page = Сторінка
notes-field-page-placeholder = напр. 213
notes-field-percent = Відсоток
notes-field-percent-placeholder = напр. 66.66
notes-field-page-invalid = Введи цілу сторінку від 1 до { $pages }.
notes-field-page-nopages = У цієї книжки немає кількості сторінок; прив'яжи думку до відсотка.
notes-field-percent-invalid = Введи відсоток від 0 до 100, до двох знаків після коми.
notes-body-label = Думка
notes-body-placeholder = Що ти думаєш…
notes-body-invalid = Спершу напиши думку.
notes-private-label = Лише для мене
notes-private-hint = Інші її не побачать, навіть коли дійдуть до цього місця.
notes-save = Зберегти думку
notes-saving = Зберігаємо…
notes-delete-confirm = Видалити цю думку?
notes-delete-confirm-hint = Цю дію не можна скасувати.
notes-delete-cancel = Залишити
notes-delete-confirm-action = Видалити
notes-deleting = Видаляємо…
notes-error-generic = Не вдалося зберегти думку. Перевір з'єднання й спробуй ще раз.
notes-error-missing = Цієї книжки або думки більше немає.
notes-error-invalid = Перевір позицію й текст і спробуй ще раз.
notes-error-no-pages = У цієї книжки немає кількості сторінок; перемкни на відсоток.

mail-verify-subject = Підтвердьте вашу email-адресу Book Club
mail-verify-body = Ваш код підтвердження: { $code }\n\nАбо відкрийте це посилання: { $link }\n\nПосилання одноразове й з часом закінчується.
mail-reset-subject = Скидання пароля Book Club
mail-reset-body = Ваш код скидання: { $code }\n\nАбо відкрийте це посилання: { $link }\n\nПосилання одноразове й з часом закінчується.

# Browser account and member management.
auth-back = Назад
auth-invalid = Перевір, що введено, і спробуй ще раз.
auth-too-many = Забагато спроб. Зачекай трохи і спробуй ще раз.
auth-error-generic = Не вдалося зв'язатися з клубом. Перевір з'єднання і спробуй ще раз.
auth-login-title = Увійти
auth-email = Електронна пошта
auth-password = Пароль
auth-login-submit = Увійти
auth-login-submitting = Входимо…
auth-login-error-bad = Неправильна пошта або пароль.
auth-login-error-verify = Ваша пошта ще не підтверджена. Спершу підтвердьте її.
auth-resend = Надіслати новий лист для підтвердження
auth-resend-sent = Якщо ця адреса потребує підтвердження, новий лист уже в дорозі.
auth-to-register = Немає акаунта? Створіть
auth-to-login = Вже є акаунт? Увійдіть
auth-to-forgot = Забули пароль?
auth-register-title = Створити акаунт
auth-register-first-name = Ім'я
auth-register-last-name = Прізвище
auth-register-submit = Створити акаунт
auth-register-submitting = Створюємо…
auth-register-error-taken = Ця пошта вже зареєстрована.
auth-register-error-mail = Не вдалося надіслати лист для підтвердження. Спробуйте пізніше.
auth-register-done-title = Майже готово
auth-register-done-body = Ми надіслали лист для підтвердження на { $email }. Відкрийте посилання з нього або введіть код.
auth-verify-open = Підтвердити пошту
auth-verify-title = Підтвердьте пошту
auth-verify-hint = Введіть код з листа або відкрийте посилання з нього.
auth-code = Код
auth-verify-submit = Підтвердити
auth-verify-submitting = Підтверджуємо…
auth-verify-done = Пошту підтверджено. Тепер можна увійти.
auth-verify-error = Цей код недійсний або прострочений.
auth-link-bad = Це посилання недійсне або прострочене.
auth-forgot-title = Забули пароль?
auth-forgot-hint = Введіть пошту — ми надішлемо посилання для скидання та код.
auth-forgot-submit = Надіслати лист для скидання
auth-forgot-submitting = Надсилаємо…
auth-forgot-done = Якщо за цією адресою є акаунт, лист для скидання вже в дорозі.
auth-reset-open = Введіть код з листа
auth-reset-title = Новий пароль
auth-reset-hint = Введіть код з листа для скидання та новий пароль.
auth-reset-password = Новий пароль
auth-reset-submit = Встановити новий пароль
auth-reset-submitting = Зберігаємо…
auth-reset-done = Пароль змінено. Увійдіть з новим паролем.
auth-link-failed-title = Це посилання Telegram не спрацювало
auth-link-failed-body = Посилання недійсне, прострочене або вже використане. Запросіть нове на сторінці профілю.
club-settings-invite-web-link = Веб-посилання
club-settings-invite-web-hint = Працює в будь-якому браузері, без Telegram.
club-settings-group-telegram-hint = Щоб прив'язати групу, ваш акаунт має бути під'єднаний до Telegram.
members-section = члени
members-loading = Завантажуємо членів…
members-load-failed = Не вдалося завантажити членів. Перевір з'єднання і спробуй ще раз.
members-empty = Членів поки немає. Поділіться посиланням-запрошенням, щоб додати людей.
members-role-owner = Власник
members-role-moderator = Модератор
members-role-member = Член
members-error = Не вдалося оновити члена. Спробуй ще раз.
members-make-moderator = Зробити модератором
members-make-member = Зробити членом
members-transfer = Зробити власником
members-transfer-confirm = Передати клуб { $name }? Ви станете модератором.
members-transfer-confirm-action = Передати
members-remove = Видалити
members-remove-confirm = Видалити { $name } з клубу?
members-cancel = Скасувати
account-section = акаунт
account-load-failed = Не вдалося завантажити стан акаунта. Перевір з'єднання і спробуй ще раз.
account-email-none = Пошти поки немає
account-email-verified = пошту підтверджено
account-email-unverified = пошту ще не підтверджено
account-add-email-hint = З поштою можна входити з будь-якого браузера.
account-add-email-submit = Додати пошту
account-add-email-submitting = Додаємо…
account-add-email-sent = Ми надіслали лист для підтвердження на { $email }. Відкрийте посилання з нього або введіть код.
account-add-email-error-taken = Ця пошта вже зареєстрована.
account-add-email-error-generic = Не вдалося додати пошту. Спробуйте пізніше.
account-telegram-linked = Telegram під'єднано
account-telegram-none = Telegram не під'єднано
account-telegram-connect = Під'єднати Telegram
account-telegram-hint = Відкрийте це посилання в Telegram, щоб під'єднати акаунт.
account-telegram-link = Посилання для Telegram
account-telegram-copy = Скопіювати посилання
account-telegram-copied = Скопійовано
account-telegram-copy-failed = Не вдалося скопіювати. Виділіть посилання і скопіюйте самі.
account-telegram-error = Не вдалося створити посилання для Telegram. Спробуйте пізніше.
account-logout = Вийти
user-settings-first-name = Ім'я
user-settings-last-name = Прізвище
