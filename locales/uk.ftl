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
