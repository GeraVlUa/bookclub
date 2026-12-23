# English strings. Keep the message keys identical to ua.ftl
# (tests/test_i18n.py checks this).

books-count = { $count ->
    [one] { $count } book
   *[other] { $count } books
}

start-greeting = Welcome to the book club! Open the app to see what we are reading and how far everyone has got.
start-open-app = Open the app
bot-command-start = Open the app
bot-command-help = How the app works

app-title = Book club

session-loading = Loading…
session-retry = Try again
session-invalid-title = We could not confirm who you are
session-invalid-body = Close the app and open it again from Telegram.
session-failed-title = Something went wrong
session-failed-body = We could not reach the club. Check your connection and try again.

session-outside-title = Open this from Telegram
session-outside-body = This page only works inside Telegram. Open the bot and start the app from there.

language-en = English
language-ua = Українська

chooser-title = Choose a club
chooser-empty-title = No clubs yet
chooser-empty-body = Open an invite link from a club admin to join a club.
chooser-empty-body-create = Open an invite link from a club admin, or create your own club below.
chooser-create = Create a club
chooser-create-hint = Start a new club and invite members with a link
chooser-join-error = That invite link is not valid or has expired.

club-create-title = New club
club-create-back = Back
club-create-name = Club name
club-create-name-placeholder = Book club
club-create-language = Language
club-create-timezone = Time zone
club-create-timezone-hint = Choose one of the supported time zones.
club-create-submit = Create club
club-create-submitting = Creating…
club-create-error-forbidden = You cannot create clubs.
club-create-error-invalid = Check the name and time zone and try again.
club-create-error-generic = Could not create the club. Check your connection and try again.

more-title = More
more-settings-label = settings
more-user-settings = Profile and settings
more-user-settings-hint = name, language and time zone
more-admin-label = for admins
more-admin-badge = only for you
more-new-reading = New reading
more-new-reading-hint = add a book and set the dates

club-settings-title = Club settings
club-settings-back = Back
club-settings-loading = Loading…
club-settings-load-failed = Could not load the club settings. Check your connection and try again.
club-settings-details = club details
club-settings-name = Club name
club-settings-language = Language
club-settings-timezone = Time zone
club-settings-save = Save changes
club-settings-saving = Saving…
club-settings-saved = Saved
club-settings-save-invalid = Check the name and time zone and try again.
club-settings-save-forbidden = You no longer have admin rights for this club.
club-settings-save-generic = Could not save. Check your connection and try again.
club-settings-invite = invite members
club-settings-invite-link = Invite link
club-settings-invite-hint = Anyone with this link can join the club.
club-settings-invite-copy = Copy link
club-settings-invite-copied = Copied
club-settings-invite-copy-failed = Could not copy. Select the link and copy it yourself.
club-settings-invite-code-only = The link is not available right now. Share this invite code: { $code }
club-settings-group = Telegram group
club-settings-group-linked = Linked to “{ $title }”
club-settings-group-linked-missing-title = Linked to a group, but the bot is not in it right now.
club-settings-group-removed = The bot is not in the linked group right now. Add it back to resume announcements.
club-settings-group-unlinked = No group linked yet. Link a group the bot is in to post announcements there.
club-settings-group-link = Link a group
club-settings-group-unlink = Unlink group
club-settings-group-unlinking = Unlinking…
club-settings-group-link-failed = Could not update the group link. Try again.
club-settings-group-link-forbidden = You do not administer that group in Telegram.
club-settings-group-link-missing = The bot is not in that group anymore. Add it to the group and try again.
club-settings-group-link-taken = That group is already linked to another club.

link-group-title = Link a group
link-group-back = Back
link-group-loading = Loading…
link-group-load-failed = Could not load your groups. Check your connection and try again.
link-group-empty-title = No groups to link
link-group-empty-body = Add the bot to a Telegram group where you are an admin, then come back here.
link-group-refresh = Refresh
link-group-choose-hint = Choose a group you administer and where the bot has been added.
link-group-linking = Linking…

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
new-reading-discussion-zone = Time in the club's zone: { $zone }. Leave both empty if it is not set yet.
new-reading-audience = for whom
new-reading-everyone = Whole club
new-reading-group = A separate group
new-reading-group-label = Group name
new-reading-submit = Publish reading
new-reading-submitting = Publishing…
new-reading-admins-only = Only admins can create readings
new-reading-error-generic = Could not publish the reading. Check your connection and try again.
new-reading-error-forbidden = You do not have the rights to do this. Close the app and open it again from the club's chat.
new-reading-error-missing = The club could not find that book. Check the form and try again.
new-reading-error-too-large = The picture is too large. Choose a smaller one.
new-reading-error-invalid = The club could not accept the form. Check the cover, the dates and the numbers, then try again.
new-reading-error-refused = The club could not accept this. Try again in a moment.
new-reading-done = Reading published
new-reading-back = Back
new-reading-pages-invalid = The page count must be a whole number, 1 or more.
new-reading-cover-too-large = That picture is too large. The limit is { $limit } MB.

tab-reading = Reading
tab-club = Club
tab-more = More

club-tab-settings = Club settings
club-tab-settings-hint = invite link, group, language and time zone
club-tab-empty-title = Club life is coming soon
club-tab-empty-body = The club's discussions and books will show up here later.

club-switcher-open = Switch club
club-switcher-title = Your clubs
club-switcher-close = Close
club-switcher-error = Could not switch clubs. Try again.

user-settings-title = Profile and settings
user-settings-back = Back
user-settings-display-name = Display name
user-settings-display-name-hint = Leave empty to use your Telegram name.
user-settings-language = Language
user-settings-timezone = Time zone
user-settings-save = Save changes
user-settings-saving = Saving…
user-settings-saved = Saved
user-settings-save-invalid = Check the name and time zone and try again.
user-settings-save-generic = Could not save. Check your connection and try again.
user-settings-club = club
user-settings-change-club = Choose another club
user-settings-change-club-hint = Go back to the list of your clubs or create a new one.

reading-title = Reading
reading-loading = Loading…
reading-load-failed = Could not load what the club is reading. Check your connection and try again.
reading-empty-title = Nothing is being read right now
reading-empty-body = When an admin starts a reading, it will show up here.
reading-banner = reading together now
reading-banner-parallel = reading in parallel
reading-banner-planned = starts { $start }
reading-group = group "{ $group }"
reading-window = { $start } – { $end }
reading-discussion = discussion { $when }
reading-percent = { $pct }%
reading-page-of = page { $page } of { $pages }
reading-not-started = You have not logged a page yet
reading-you = You
reading-you-short = you
reading-you-initial = Y
reading-club-pace = club at { $pct }%
reading-club-not-started = nobody has started yet
reading-log-page = I'm on page…
reading-log-percent = How far am I…
reading-readers-title = Reading with you
reading-readers-count = { $count ->
    [one] { $count } reader
   *[other] { $count } readers
}
reading-readers-more = { $count } more →
reading-reader-no-progress = just started
reading-not-joined = You have not joined
reading-join = Join
reading-joining = Joining…
reading-error-closed = This reading is closed, or you are not in it. The list has been refreshed.
reading-error-missing = This reading is no longer there. The list has been refreshed.
reading-error-generic = Could not save. Check your connection and try again.
reading-stale = Could not refresh. What you see may be out of date.

reading-sheet-title-page = Which page are you on?
reading-sheet-title-percent = How far have you got?
reading-sheet-page-label = Page
reading-sheet-percent-label = Percent
reading-sheet-save = Save
reading-sheet-saving = Saving…
reading-sheet-close = Close
reading-sheet-invalid-page = Enter a whole page from 1 to { $pages }.
reading-sheet-invalid-percent = Enter a whole number from 1 to 100.

app-crashed-title = Something went wrong
app-crashed-body = The app hit a problem. Reload it to carry on.
app-crashed-reload = Reload

tab-shelf = Shelf
tab-notes = Thoughts

date-picker-placeholder = Pick a date
date-picker-close = Close
date-picker-previous-month = Previous month
date-picker-next-month = Next month
date-picker-today = Today
date-picker-clear = Clear
time-picker-placeholder = Pick a time
time-picker-hour = Hour
time-picker-minute = Minute
time-picker-done = Done

shelf-title = Your shelf
shelf-loading = Loading your shelf…
shelf-load-failed = Could not load your shelf. Check your connection and try again.
shelf-retry = Retry
shelf-stats-load-failed = Could not load your year in numbers.
shelf-year-label = Year
shelf-stat-books = { $count ->
    [one] book
   *[other] books
}
shelf-stat-pages = { $count ->
    [one] page
   *[other] pages
}
shelf-stat-discussions = { $count ->
    [one] discussion
   *[other] discussions
}
shelf-status-read = Read
shelf-status-reading = Reading
shelf-status-own = Just own
shelf-status-label = Shelf status
shelf-search-label = Search by title or author
shelf-search-placeholder = Search books
shelf-view-label = View
shelf-view-grid = Covers
shelf-view-list = List
shelf-add = Add a book
shelf-empty-title = Nothing here yet
shelf-empty-body = Add a book you read, are reading or simply own.
shelf-empty-filtered = No books match this search.
shelf-year-title = Year in numbers
shelf-chart-label = Books finished per month
shelf-year-empty = No finished books in { $year } yet.
shelf-books-count = { $count ->
    [one] { $count } book
   *[other] { $count } books
}
shelf-year-best = Busiest month — { $month }, { $books }
shelf-open-edit = Edit { $title }
shelf-finished-date = Finished { $date }
shelf-finished-on = Finished on
shelf-finished-placeholder = Pick a finished date
shelf-add-title = Add a book
shelf-edit-title = Edit book
shelf-close = Close
shelf-title-field = Title
shelf-title-placeholder = Book title
shelf-author = Author
shelf-author-placeholder = Author
shelf-pages = Pages
shelf-pages-placeholder = Pages
shelf-pages-invalid = The page count must be a whole number, 1 or more.
shelf-rating = Rating
shelf-rating-value = { $n } of 5 kisses
shelf-rating-clear = No rating
shelf-save = Save
shelf-saving = Saving…
shelf-delete = Remove from shelf
shelf-deleting = Removing…
shelf-error-generic = Could not save the book. Check your connection and try again.
shelf-error-forbidden = This book belongs to a club reading; its details can only be changed with the reading.
shelf-error-missing = This book is no longer on your shelf.
shelf-error-too-large = That picture is too large. Choose a smaller one.
shelf-error-invalid = Check the form and try again.
shelf-error-refused = The club could not accept this. Try again in a moment.
shelf-pagination-prev = Previous
shelf-pagination-next = Next
shelf-pagination-info = Page { $page } of { $pages }

notes-title = Thoughts
notes-add = + Add
notes-add-aria = Add a thought
notes-loading = Loading thoughts…
notes-load-failed = Could not load thoughts. Check your connection and try again.
notes-retry = Retry
notes-empty-title = No thoughts yet
notes-empty-body = Pick a book you are reading or keep on your shelf to write the first thought.
notes-pick-book = Pick a book
notes-no-thoughts = No thoughts here yet.
notes-change-book = Change book
notes-picker-title = Choose a book
notes-picker-close = Close
notes-current-section = Reading now
notes-shelf-section = On your shelf
notes-count = { $count ->
    [one] { $count } thought
   *[other] { $count } thoughts
}
notes-scope-label = Whose thoughts to show
notes-scope-mine = Only mine
notes-scope-all = All thoughts
notes-mine = You
notes-anchor-page = p. { $page }
notes-anchor-percent = { $pct }%
notes-private = only for you 🔒
notes-edit = Edit
notes-edit-aria = Edit the thought
notes-delete = Delete
notes-delete-aria = Delete the thought
notes-locked-title = Spoilers ahead 🙈
notes-locked-pages = { $count ->
    [one] { $count } thought from pages { $from }–{ $to } will open when you read that far
   *[other] { $count } thoughts from pages { $from }–{ $to } will open when you read that far
}
notes-locked-percent = { $count ->
    [one] { $count } thought from { $from }%–{ $to }% will open when you read that far
   *[other] { $count } thoughts from { $from }%–{ $to }% will open when you read that far
}
notes-history-open = Past readings
notes-history-title = Past readings
notes-history-back = Back
notes-editor-add-title = New thought
notes-editor-edit-title = Edit thought
notes-editor-close = Close
notes-editor-anchor-label = Where in the book?
notes-unit-label = Anchor unit
notes-unit-page = Page
notes-unit-percent = Percent
notes-field-page = Page
notes-field-page-placeholder = e.g. 213
notes-field-percent = Percent
notes-field-percent-placeholder = e.g. 66.66
notes-field-page-invalid = Enter a whole page from 1 to { $pages }.
notes-field-page-nopages = This book has no page count; anchor the thought by percentage.
notes-field-percent-invalid = Enter a percentage from 0 to 100, with up to two decimals.
notes-body-label = Thought
notes-body-placeholder = What you are thinking…
notes-body-invalid = Write a thought first.
notes-private-label = Only for me
notes-private-hint = Others will not see it, even when they reach this point.
notes-save = Save thought
notes-saving = Saving…
notes-delete-confirm = Delete this thought?
notes-delete-confirm-hint = This cannot be undone.
notes-delete-cancel = Keep it
notes-delete-confirm-action = Delete
notes-deleting = Deleting…
notes-error-generic = Could not save the thought. Check your connection and try again.
notes-error-missing = This book or thought is no longer available.
notes-error-invalid = Check the anchor and text, then try again.
notes-error-no-pages = This book has no page count; switch to a percentage.
