# English strings. Keep the message keys identical to uk.ftl
# (tests/test_i18n.py checks this).

books-count = { $count ->
    [one] { $count } book
   *[other] { $count } books
}

start-greeting = Welcome to the book club! Open the app to see what we are reading and how far everyone has got.
start-open-app = Open the app

app-title = Book club

setup-message = Thanks for adding me! Choose the club's language and time zone. Now: { $language }, { $timezone }. An admin can change both later in the app.
setup-language-en = English
setup-language-uk = Українська
setup-suggested = ★ { $label }
setup-admin-only = Only a group admin can change this.
setup-admin-needed = I can only set up the club when a group admin adds me. Please ask an admin to remove me and add me again.
setup-saved = Saved: { $language }, { $timezone }.
