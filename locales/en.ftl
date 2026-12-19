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

new-reading-title = New reading
new-reading-cover = cover
new-reading-cover-file = Choose a picture
new-reading-cover-file-hint = From the gallery or the camera. JPG or PNG, ideally 600×900.
new-reading-cover-file-picked = Picked: { $name }
new-reading-cover-or = or paste a link, I will fetch the picture
new-reading-cover-url = Link to a cover
new-reading-book = book
new-reading-book-title = Book title
new-reading-author = Author
new-reading-pages = Pages
new-reading-when = when we read
new-reading-starts = From
new-reading-ends = To
new-reading-window-order = The reading cannot end before it starts.
new-reading-discussion = discussion
new-reading-discussion-date = Discussion date
new-reading-discussion-time = Discussion time
new-reading-discussion-zone = Time in your phone's zone: { $zone }. Leave both empty if it is not set yet.
new-reading-audience = for whom
new-reading-everyone = Whole club
new-reading-group = A separate group
new-reading-group-label = Group name
new-reading-submit = Publish reading
new-reading-submitting = Publishing…
new-reading-admins-only = Only admins can create readings
new-reading-error-server = The club could not accept this: { $detail }
new-reading-error-generic = Could not publish the reading. Check your connection and try again.
new-reading-done = Reading published
new-reading-back = Back
new-reading-pages-invalid = The page count must be a whole number, 1 or more.
new-reading-cover-too-large = That picture is too large. The limit is { $limit } MB.
