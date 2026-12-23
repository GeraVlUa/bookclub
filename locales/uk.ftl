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

app-title = Книжковий клуб

setup-message = Дякуємо, що додали мене! Оберіть мову і часовий пояс клубу. Зараз: { $language }, { $timezone }. Адміністратор зможе змінити обидва пізніше в застосунку.
setup-language-en = English
setup-language-uk = Українська
setup-suggested = ★ { $label }
setup-admin-only = Це може змінити лише адміністратор групи.
setup-admin-needed = Налаштувати клуб можна, лише якщо мене додає адміністратор групи. Попросіть адміністратора прибрати мене і додати знову.
setup-saved = Збережено: { $language }, { $timezone }.

session-loading = Завантаження…
session-retry = Спробувати ще раз
session-invalid-title = Не вдалося підтвердити, хто ви
session-invalid-body = Закрийте застосунок і відкрийте його знову з чату клубу в Telegram.
session-left-title = Цей застосунок для учасниць клубу
session-left-body = Зараз вас немає в груповому чаті клубу. Якщо ви вийшли або вас видалили, попросіть адміністраторку додати вас назад і відкрийте застосунок знову.
session-no-club-title = Клуб ще не налаштовано
session-no-club-body = Бота ще не додано до групового чату клубу. Адміністраторка має додати його туди. Потім спробуйте ще раз.
session-failed-title = Щось пішло не так
session-failed-body = Не вдалося зв'язатися з клубом. Перевірте з'єднання і спробуйте ще раз.

more-title = Ще
more-admin-label = адміністраторкам
more-admin-badge = тільки для вас
more-new-reading = Нове читання
more-new-reading-hint = додати книжку й призначити дати

session-outside-title = Відкрийте це з Telegram
session-outside-body = Ця сторінка працює лише всередині Telegram. Відкрийте чат клубу і запустіть застосунок звідти.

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
tab-more = Ще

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
