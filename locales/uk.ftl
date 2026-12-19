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
