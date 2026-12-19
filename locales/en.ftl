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

session-loading = Loading…
session-retry = Try again
session-invalid-title = We could not confirm who you are
session-invalid-body = Close the app and open it again from the club's chat in Telegram.
session-left-title = This app is for club members
session-left-body = You are not in the club's group chat right now. If you left or were removed, ask an admin to add you back, then open the app again.
session-no-club-title = The club is not set up yet
session-no-club-body = The bot has not been added to the club's group chat yet. An admin needs to add it there. Then try again.
session-failed-title = Something went wrong
session-failed-body = We could not reach the club. Check your connection and try again.

more-title = More
more-admin-label = for admins
more-admin-badge = only for you
more-new-reading = New reading
more-new-reading-hint = add a book and set the dates

session-outside-title = Open this from Telegram
session-outside-body = This page only works inside Telegram. Open the club's chat and start the app from there.

reading-announcement-title = 📖 New reading: { $title }
reading-announcement-author = by { $author }
reading-announcement-group = Group: { $group }
reading-announcement-window = We read from { $start } to { $end }
reading-announcement-discussion = Discussion: { $when }
reading-announcement-open = Open in the app
