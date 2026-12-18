# English strings. Keep the message keys identical to uk.ftl
# (tests/test_i18n.py checks this).

books-count = { $count ->
    [one] { $count } book
   *[other] { $count } books
}
