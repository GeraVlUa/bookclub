# Telegram book club: bot + mini app

**Date:** 2026-12-18
**Status:** approved 2026-12-18 — plan at `docs/superpowers/plans/2026-12-18-bookclub-stages-0-3.md`
**Club:** Пліткарський 💋 Книжковий Клуб (@bookclub_gossip), ~30 members

---

## 1. Why this exists

The club reads in rounds — a week or a month per book, sometimes two books at once for
different groups — and each round ends in an online discussion. All of it currently lives in
the group chat: who joined, who is on which page, who will finish before the discussion. In a
chat that is visible for about a second and then sinks.

The app should give what a chat cannot: **your own progress and the progress of everyone
reading the same book**, side by side, at any moment. Plus an accumulating history — what the
club has read, how many discussions there were, who took part — because the club already
publishes that kind of summary once a year by hand.

The second reason is less obvious but matters more day to day: **spoilers**. In a chat you
cannot write a thought about the middle of a book without ruining it for whoever is still at
the start. In the app you can: a thought is anchored to a page, and you only see the ones that
do not run ahead of you. That is the main reason to open the app rather than the chat.

---

## 2. Goals

1. A member marks what page she is on in two taps, and sees where everyone else is.
2. An admin plans a reading — book, reading window, discussion date — and publishes the
   announcement to the chat in one action.
3. The club accumulates history: a shelf of what was read, yearly statistics, discussion
   attendance.
4. Thoughts about a book can be left without risking someone else's read.
5. The app looks like this club, not like a default Telegram app.

## 3. Non-goals

- **Not a reader.** No book text in the app, ever. Progress is typed by hand.
- **Not a book catalogue.** No Goodreads or Google Books integration in the first version.
  Books are entered through the admin screen.
- **Not a chat.** Conversation stays in Telegram. The app holds only page-anchored thoughts.
- **Not a social network.** No feed, no following, no likes on profiles.
- **Not a web app.** It runs inside Telegram only. Outside it, redirect to the bot.
- **Not a multi-club service.** One club running now. The schema is ready for more (see 7.2).
- **Not translating what members write.** Book titles, notes, group labels and the club's own
  name are content, not interface. They are stored and shown exactly as entered, in whatever
  language they were written.

## 4. Anti-goals — what would make this a failure even if it technically works

- **The admin has to maintain a member list by hand.** If an admin must "add" anyone, we have
  lost. A member must appear by herself the first time she opens the app.
- **A separate login or a separate admin system.** Rights must come from Telegram itself.
- **Logging progress takes more than two taps.** If it is a ritual, nobody will do it.
- **A spoiler leaked.** One ruined book and the feature has no trust left.
- **It looks like a generated admin panel.** The club has a strong visual identity (hot pink,
  XOXO, lipstick marks, crumpled paper). An app that does not carry it is a stranger.

---

## 5. Constraints

### 5.1 Telegram, verified against the documentation

| Constraint | Consequence for the design |
|---|---|
| **The club lives in an ordinary group (supergroup)**, not a channel. Confirmed by the owner. | A club can be linked to a group later, from the app; the bot must be an admin there to post announcements. `getChatMember` only checks whether a linked Telegram identity administers a group being linked; app rights come from `club_members` and `clubs.owner_id`. Opening the app does not require group membership. One `tg_chat_id`, not two. |
| The bot **cannot enumerate group members**. `getChatMember` only checks one specific user. | The app's member list comes from `club_members`, not Telegram. A member materializes in the database when she opens the app or joins by invite code. |
| `web_app` buttons (`InlineKeyboardButton.web_app`, `KeyboardButton.web_app`) work **only in a private chat** with the bot. | The group announcement cannot carry an "Open app" button of that type. We use a plain `url` button pointing at the **direct link**: `https://t.me/<bot>/<app>?startapp=reading_<id>`. Those links open from anywhere, and `startapp` (up to 512 characters) carries which reading to open. |
| `initData` is signed by Telegram and validated server-side with the bot secret. | Telegram identity cannot be forged. Browser users additionally have email/password identity; both resolve to the same global `users` row. |
| Chat and profile accent colors are a fixed numbered Telegram palette (`accent_color_id`). Bot messages render in the reader's own theme. | Branding in the chat is carried by **images**, not colors. An announcement is always a picture: the cover on a branded background. |
| Inside the mini app Telegram imposes nothing: `themeParams` is an offer that can be ignored. `setHeaderColor` accepts an arbitrary color since Bot API 6.9, `setBackgroundColor` since 6.1, `setBottomBarColor` since 7.10. | The pink theme works in full, including the chrome around the page. |
| `shareToStory` is available since Bot API 7.8. | The "share to stories" button on the statistics screen is real. |

### 5.2 Other

- **The app is multilingual, English by default.** The locale is picked per club when the club
  is created in the mini app. English and Ukrainian ship first; a third language is a file, not
  a project. See 7.9. (Documentation and code are English either way — see the repo's
  `CLAUDE.md`.)
- **The scale is tiny:** ~30 people, a couple of readings at a time, dozens of books a year.
  That rules out anything whose purpose is to optimize load.
- **Budget** around $5/month, one owner, no support team.
- **One developer**, who will not be reading this code every day either. So: as few moving
  parts as possible, and as few services that can fail silently.

---

## 6. Approaches

### Considered

**A. Python: FastAPI + aiogram, React on the front end.** One repository, one container.
FastAPI serves the API and the built mini app; the bot webhook is a route on the same app.
*Downside:* two languages in one project, so entity shapes exist in both Pydantic and
TypeScript. Mitigated by generation — see below.

**B. One TypeScript monolith.** grammY (bot) + Hono (API) + React/Vite + Postgres, types
shared directly between front end and back end through a `shared` package.
*Downside:* none of substance at this scale; it was the original recommendation purely because
one language means one definition of every type.

**C. Cloudflare Workers + D1 + R2.** Effectively free at this scale, with reminders on Cron
Triggers. FastAPI itself does run there — Python Workers ship an ASGI server for exactly this.
*Downside:* the free plan allows **10 ms of CPU per request**, and the runtime is Pyodide, so
only pure-Python and PyEmscripten wheels install. aiogram is built on aiohttp and does not
install; the Bot API would have to be called by hand. Postgres is not a Cloudflare product — D1
is SQLite, and reaching a real Postgres needs Hyperdrive plus a JavaScript driver through the
FFI. Covers would move from the database to R2. Three rewrites to save about $5 a month.
Rejected — but see `docs/deployment.md` for the part of Cloudflare that is worth using.

### Chosen: **A**

**This is the owner's decision, not a recommendation of mine.** I had recommended B, on the
grounds that a single language means every entity is described exactly once. The owner chose
FastAPI; that is their call and it is recorded here so the reasoning is not lost.

The one real cost of A is that `Reading`, `Member`, `Progress` and `Note` now exist twice —
as Pydantic models on the server and as TypeScript types in the app — and hand-syncing them
would guarantee drift. So we do not hand-sync them:

> FastAPI generates an OpenAPI schema from the Pydantic models automatically.
> `openapi-typescript` turns that schema into `app/src/api/types.ts` as a build step.
> The generated file is committed, never edited, and regenerating it is part of the build.

A server-side shape change that the front end has not caught up with then fails at `tsc`, not
at runtime in someone's Telegram. That recovers most of what approach B gave for free. What it
does not recover: the check only runs when someone regenerates, so regeneration belongs in CI
rather than in a developer's memory.

---

## 7. Implementation decisions

### 7.1 Shape of the system

One process, one container:

```
bookclub/
  server/      FastAPI + aiogram + APScheduler, one ASGI app
  app/         React + Vite, the mini app
  locales/     Fluent .ftl files, read by both
```

The server serves both the API and the built front end — one origin, no CORS.

**The bot is a route, not a second service.** aiogram 3 can take an update from any web
framework: a FastAPI endpoint validates the JSON into an `Update` and hands it to
`dispatcher.feed_update(bot, update)`. So the webhook is `POST /tg/webhook` on the same ASGI
app as everything else, protected by the `secret_token` passed to `set_webhook` on startup.
Locally the bot runs on long polling instead, so no tunnel is needed for it. See
`docs/local-dev.md`.

Layout detail is in `docs/structure.md`.

**One repository, not two.** With the server in Python and the app in TypeScript, the
temptation to split them is stronger than it was — and it is still the wrong call. The
generated type boundary only works if both sides sit in one commit: regenerating
`app/src/api/types.ts` from the server's schema and checking it in CI requires both to be
present. Split the repository and that check becomes a cross-repo dance that will be skipped
the first time someone is in a hurry. One repo also means one deploy, so the API and the mini
app can never drift out of version with each other.

Splitting would start to make sense if the mini app were deployed separately from the API (to a
CDN, say) or if different people owned the parts. Neither is true, and the first is actively
undesirable here — serving both from one origin is what removes CORS from the picture.

### 7.2 Data

Postgres. **Club-scoped tables carry `club_id` from day one**, even though there is one club.
This is the single concession to the future: adding a second club later becomes configuration
rather than a rewrite. The deliberate global exceptions are identity and account tables:
`users`, `external_providers`, `timezones`, `user_settings`, `auth_sessions`, `auth_tokens` and
`chat_installations`.

```sql
clubs          (id, tg_chat_id, title, owner_id, invite_code, locale, timezone, created_at)
                -- tg_chat_id: null until an admin links a group; unique: one chat ↔ one club
                -- owner_id: the creator; not null; the source of truth for ownership
                -- invite_code: bearer capability behind startapp=join_<code> and ?join=<code>
                -- locale: 'en' by default, chosen when the club is created; drives bot
                --   announcements and is the last fallback for the app UI language
                -- timezone: a row in `timezones`; the server reads a typed discussion
                --   wall-clock time in this zone
users          (id, first_name, last_name, tokens_valid_after, created_at)
                -- one global person, independent of how she signs in
                -- tokens_valid_after: JWTs issued earlier are refused (password reset)
external_providers (id, user_id, provider, ext_id, password_hash, verified_at,
                username, photo_url, language_code, created_at, updated_at)
                -- provider: telegram | email; unique (provider, ext_id) and (user_id, provider)
                -- Telegram ext_id is the numeric id as text; email ext_id is normalized lowercase
                -- password_hash and verified_at belong to the email identity only
club_members   (club_id, user_id, role, settings, created_at, updated_at)
                -- access to a club is this row (invite link or creation); group membership
                --   is not required
                -- role: owner | moderator | member; clubs.owner_id mirrors the owner row
                -- settings is JSONB, including dm_allowed (default false)
timezones      (name)
                -- dictionary of selectable zones, seeded with UTC, Europe/Kyiv,
                --   Europe/Berlin; every time zone a club or user saves must be in it
user_settings  (id, user_id, key, value)
                -- global per user, not per club; value is JSONB, unique (user_id, key)
                -- known keys: locale, timezone; absent means "use fallback"
auth_sessions  (id, user_id, token_hash, expires_at, revoked_at, created_at, updated_at)
                -- browser refresh sessions; only the hash of the opaque cookie token is stored
auth_tokens    (id, user_id, purpose, token_hash, code_hash, ext_id, payload,
                expires_at, used_at, created_at)
                -- one-time email verification, password reset and account-linking secrets
chat_installations (id, tg_chat_id, title, installed_at, removed_at)
                -- the bot's presence registry; no club_id (the link lives on clubs)
                -- removed_at keeps the row so re-adding is silent and the club link stays
books          (id, club_id, title, author, pages, cover_mime, cover_bytes,
                added_by, created_at)
readings       (id, club_id, book_id, group_label, starts_on, ends_on,
                discussion_at, status, announce_message_id, created_by, created_at)
participations (id, club_id, reading_id, user_id, joined_at, finished_at, rating)
progress       (id, club_id, participation_id, pct, raw_value, raw_unit, created_at)
                -- append-only; pct numeric(5,2) — canonical position 0..100
                -- raw_unit: page | percent | minutes (what the person actually typed)
notes          (id, club_id, user_id, book_id, raw_value, raw_unit, pct, body,
                is_private, created_at, updated_at)
                -- a thought belongs to (user_id, book_id), not to one reading: the same book
                --   keeps one conversation across clubs and parallel readings
                -- club_id records where it was written (audit/origin only)
                -- raw_unit: page | percent; raw_value keeps what she typed; pct is canonical
                --   page anchors are whole pages within books.pages (when the book has one);
                --   percent anchors allow two decimals; 0 <= pct <= 100
attendance     (club_id, reading_id, user_id, state, attended)
                -- state: going | maybe | no (said in advance)
                -- attended: boolean, set by an admin after the discussion
user_books      (id, club_id, user_id, book_id, status, rating, finished_on, created_at)
                -- the member's private shelf; status: read | reading | own
                -- unique (club_id, user_id, book_id); rating 1..5 and finished_on
                -- are for read entries; finished_on drives the yearly statistics
```

Decisions inside the schema:

- **`progress` is a log, not a column.** Current position is the latest row. One extra query,
  but it gives the pace chart and the "year in numbers" summary — which the club publishes
  anyway — for free.
- **The canonical unit of progress is a percentage, not a page.** Input can be whatever is
  convenient: a page (the default, computed against `books.pages`), a percentage, or audio
  minutes; `raw_value` and `raw_unit` keep what the person actually entered. The reason: both
  the percentage and the spoiler protection rest on a position in the book, and page 214 in a
  paperback, in an e-book and in audio are three different places. If it turns out everyone
  reads paper, the interface does not change at all — people still type pages and see pages.
  The hedge costs two columns.
- **Covers live in Postgres (`bytea`)**, not in S3/R2. Dozens of images a year is megabytes.
  Separate storage adds a dependency that can fail quietly and buys nothing here. Served from
  `GET /api/books/:bookId/cover` with a long `Cache-Control`; resized to ~800px on upload.
- **`group_label` is plain text** ("Group A", "The slower readers"). Two parallel readings are
  two rows in `readings` with different labels. No group tables: a 30-person club does not
  need subgroup membership, the label exists only to tell the readings apart in the interface.
- **`notes.is_private`** is a note to self, visible only to its author. Every other note falls
  under the spoiler rule.
- **Thoughts are keyed by `(user_id, book_id)`, not by participation.** A book read in two
  clubs, or in two parallel groups, has one set of thoughts; `club_id` is only the origin of
  the row. Access to a book in the current club is still required (a joined non-cancelled
  reading or a shelf entry), and the spoiler rule uses her effective progress across every
  non-cancelled reading of that book plus her shelf (`read` unlocks, a finished participation
  unlocks).
- **`attendance.attended` is separate from `state`.** "Said she would come" and "came" are
  different facts, and the yearly statistics promise the second one. After the discussion an
  admin marks who was there on a single screen. Rankings count `attended`, not the RSVP.
- **`user_books` is a private shelf per member inside a club.** It replaces the early
  `wishes` sketch (migration 0007 drops that unused table and backfills existing
  `participations` into `user_books`). Its statuses are `read`, `reading` and `own` ("Є просто"
  — a book she owns without having started it). A row in `books` can exist without any club
  reading, precisely for this. Joining a club reading marks the book `reading`; finishing it
  marks it `read` with the optional rating and a finished date on the club's clock, while
  re-joining clears the previous rating and date for the new round.

### 7.3 Access control

A person is one global `users` row. She signs in either with Telegram `initData` or with
email/password; both resolve to the same `users.id`, and `external_providers` says which
identities are linked. Access to a club is the **`club_members` row**. A club is created by any
signed-in user, who becomes `clubs.owner_id`, or joined by an invite code — a bearer capability
behind `startapp=join_<code>` or the browser link `?join=<code>`. Telegram group membership is
not required to open the app. The bot in a group is a separate thing: it is where announcements
go, and the club is linked to it later.

1. Telegram entry posts `initData` to `POST /api/session`; browser entry uses
   `POST /api/auth/login` or `/register`. Both answer with a user-only JWT and the chooser: the
   user and the clubs she has a `club_members` row for. Pure database work — no Telegram call —
   so the chooser renders even when Telegram is unreachable.
2. The JWT carries only `user_id`, `iat` and `exp`, and lasts seven days. Club-scoped requests
   also carry `X-Club-Id`; the server checks the `club_members` row on every request, so removal
   from a club ends access at once. Browser refresh uses a rotated HttpOnly cookie session.
3. `POST /api/session/club` checks membership and returns the club's role and permissions. It
   does not issue a different token: the same user JWT works across clubs.
4. **Rights** come from `club_members.role` and `clubs.owner_id`:
   - `owner`: all permissions, including members and group linking;
   - `moderator`: settings, books, readings and announcements;
   - `member`: ordinary member features only.
   Telegram no longer decides app rights. It is consulted only when linking a group, to check
   that the caller's linked Telegram account administers that chat.
5. Every protected endpoint performs its own permission check and never trusts the front end.

**Linking a club to a group** is an owner/permission act on both sides: the caller needs
`club.group.link`, the bot must be present in the target chat (an active `chat_installations`
row), the chat must not already be linked to another club (unique `clubs.tg_chat_id`), and the
caller's linked Telegram account must administer that chat (asked of Telegram). An account with
no linked Telegram identity cannot link or list chats. A mini app cannot enumerate a person's
Telegram chats, so the linkable list is the bot's active installations filtered by Telegram's
admin answer for the linked identity.

**The bot in groups** is silent: adding it records (or reactivates) a `chat_installations` row —
no message, no club, no language question. Removing it sets `removed_at`; the club's link and
the row stay, announcements pause, and re-adding is silent and instant. Announcements refuse
cleanly with `NotLinkedError` when the club has no linked group.

### 7.4 The spoiler rule

A note anchored at position `N%` is visible to a member if her effective progress in the book
is `>= N%`. Her own notes are always visible, including private ones. Effective progress is the
maximum of the latest position in each non-cancelled reading of that book across all her clubs;
finishing any participation, or marking the book `read` on any shelf, counts as 100. Private
notes of other members are never returned or counted.

Two separate responses keep the interface honest. The visible-notes response carries only
thoughts she may read, ordered by position then creation. The locked-summary response carries
only a count and the approximate page/percent range: no bodies, authors or ids. When the book
has pages, the interface says "12 thoughts from pages 214–368"; without a page count it falls
back to percentages. Percent anchors accept up to two decimals (`66.66`); page anchors require
a whole page within the book's page count, and are refused with 400 when the book has none.

Access is per book in the current club: joined non-cancelled readings and the member's shelf
both open a book; a shelf-only book exposes only her own thoughts and an empty locked summary.
Filtering happens **on the server**: hidden text is never sent to the client at all. Opening
DevTools cannot reveal a spoiler.

### 7.5 API

```
GET    /api/timezones                    public dictionary: list of supported IANA zones
POST   /api/auth/register                email/password registration; sends verification email
POST   /api/auth/login                   email/password → user JWT + chooser + refresh cookie
POST   /api/auth/verify-email            code or one-time link confirms an email
POST   /api/auth/resend-verification     send another verification email
POST   /api/auth/forgot-password         start a reset; the answer never confirms the account
POST   /api/auth/reset-password          set a new password and invalidate old tokens/sessions
POST   /api/auth/refresh                 rotate the refresh cookie; answer a new 7-day JWT
POST   /api/auth/logout                  revoke this browser's refresh session
GET    /api/auth/me                      the caller's account state: email, Telegram link
POST   /api/auth/link-telegram           initData + one-time token links Telegram to the account
POST   /api/session                      initData → user JWT + chooser
GET    /api/session                      bearer JWT → user JWT + chooser (browser restore)
POST   /api/session/club                 bearer JWT + club_id → club role and permissions
POST   /api/clubs                        bearer JWT; create a club, creator becomes owner
POST   /api/clubs/join                   bearer JWT + invite code (idempotent)
GET    /api/clubs/linkable-chats         active installations the linked Telegram account administers
GET    /api/clubs/current                settings view: owner, invite links, linked group
PATCH  /api/clubs/current                change title, locale, timezone
GET    /api/clubs/current/members        owner: members with roles
PATCH  /api/clubs/current/members/:id    owner: change moderator/member role
DELETE /api/clubs/current/members/:id    owner: remove a member (not the owner)
POST   /api/clubs/current/ownership      owner: transfer the club to another member
PATCH  /api/clubs/current/link           link a group, or unlink with null
GET    /api/users/me                     the caller's profile (first/last name, Telegram profile)
GET    /api/users/me/settings            the caller's effective locale, timezone, first/last name
PATCH  /api/users/me/settings            change first/last name, locale, timezone
POST   /api/users/me/email               add an email identity and send confirmation
POST   /api/users/me/telegram/link       create a one-time Telegram-link deep link
GET    /api/home                         active readings, my progress, everyone else's
POST   /api/readings/:id/join            join a reading
POST   /api/readings/:id/progress        { value, unit }  → pct
POST   /api/readings/:id/finish          { rating }
GET    /api/notes/contexts                books for Thoughts: current readings, shelf, history with thoughts
GET    /api/books/:bookId/notes           visible thoughts (scope=mine default | all), server-filtered
GET    /api/books/:bookId/notes/locked    locked summary: count + range only, no text/authors/ids
POST   /api/books/:bookId/notes           { unit: page|percent, value, body, is_private }
PATCH  /api/notes/:noteId                 edit own thought: body, privacy, or anchor pair
DELETE /api/notes/:noteId                 delete own thought (204)
POST   /api/readings/:id/attendance      { state }
GET    /api/books                        my private shelf: filter by status/search/year, paged counts, year list
GET    /api/books/stats                  my "year in numbers": finished books, pages, discussions, busiest month
POST   /api/books                        add a book to my shelf (multipart cover or link)
PATCH  /api/books/:bookId                edit shelf fields; book details only when she added it and no reading uses it
DELETE /api/books/:bookId                remove a book from my shelf
GET    /api/club                         next discussion, book ranking for the year
GET    /api/books/:bookId/cover          cover image (session-gated, club-scoped; shelf-only covers stay private)
POST   /api/admin/books                  multipart, cover upload
POST   /api/admin/readings               create a reading
PATCH  /api/admin/readings/:id           fix the date, window or label
DELETE /api/admin/readings/:id           cancel a reading
PATCH  /api/admin/books/:id              fix a book or its cover
POST   /api/admin/readings/:id/announce  publish the announcement to the chat
PATCH  /api/admin/readings/:id/announce  re-issue the announcement (editMessageCaption)
POST   /api/admin/readings/:id/attended  { member_ids } — who actually came
GET    /api/admin/stats
```

The session is a user-only JWT issued after Telegram `initData` validation or browser email
login. It lasts seven days and contains no club id; club context is the `X-Club-Id` header and
is checked against `club_members` on every request. Browser clients keep the JWT in storage and
rotate a refresh session in an HttpOnly cookie; Telegram clients can simply post fresh
`initData` on the next entry.

### 7.6 The bot

The bot is deliberately dumb. It does four things:

1. **`/start` and `/help`** in a private chat — a greeting or help text with a button that opens
   the app. The bot's persistent menu button (`MenuButtonWebApp`) opens the same app, and its
   command menu includes only `/start` and `/help`; group chats keep no command menu.
2. **Added to or removed from a group** — silent install registry only. Adding records the chat
   in `chat_installations` (no message, no club, no language question). Removing marks it removed
   but keeps the row and any club link, so announcements pause and re-adding is silent and
   instant. Clubs are created in the mini app, not here.
3. **Announce a reading.** An admin taps "Announce" in the app → the bot posts a picture to the
   linked group (the cover on a branded background) with text and two buttons: a `url` button to
   `t.me/<bot>/<app>?startapp=reading_<id>`, and a callback button "Читаю 💋" that joins the
   reading straight from the chat and updates the counter in the caption. A club with no linked
   group refuses with `NotLinkedError`.
4. **Reminders.** APScheduler in the same process: a message to the group a day before the
   discussion and a day before the reading window closes.

   The "Нагадати" button next to the discussion (the Club tab) works like this: on first tap it
   calls `requestWriteAccess`, and Telegram shows its standard prompt for permission to write
   in private. If she agrees → `club_members.settings.dm_allowed = true`, and the bot sends her a personal
   reminder an hour before the discussion. If she declines → the button honestly goes quiet
   with the caption "only in the club chat". For 30 people a personal broadcast is 30 messages
   once per round, so it needs no infrastructure of its own.

Nothing else, and nothing else should be added. Progress is not entered through commands —
that is what the app is for.

### 7.7 Look and feel

The mockups are drawn and approved (the "paper" variant). They live in **`docs/mockups/`** and
open with a double click, no server needed: `all-screens.html` (all five tabs plus the admin
section), `admin-add-book.html` (the new-reading form and an example announcement in the chat),
`home-gossip.html` (light and dark themes side by side). This is working HTML rather than
Figma, so markup can be lifted from it directly. The crumpled paper and the announcement
background are built from layered radial gradients; there are no separate asset files.

Design system:

- **Colors:** hot pink `#E8457E`, blush `#FBD9E3` / `#FCDCE7`, paper `#FDF2F4`, white cards,
  ink `#1A1014`, dim text `#9B7A86`, hairline `#F6DFE7`.
- **Typefaces:** Playfair Display italic (headings), Caveat (handwritten asides), Onest (UI).
  All with full Cyrillic coverage.
- **Details:** a finished book is marked with 💋 rather than a tick; the background is crumpled
  paper made of layered radial gradients; the progress bar carries a **pace tick** — the club
  average, so you can see you are behind.

The theme is **always light, regardless of the Telegram theme**. The brand matters more than
the system theme; a dark variant ("noir") is drawn and kept in reserve in case the light one
turns out to be harsh in dark mode.

Through JS: `setHeaderColor('#FDF2F4')`, `setBackgroundColor`, `setBottomBarColor`,
`BackButton` for drilling down, `HapticFeedback` on progress entry, `expand()` at launch.

### 7.8 Screens

Five tabs, all already mocked up. Tab labels below are given in Ukrainian because that is the
shipped UI copy.

| Tab | What is on it |
|---|---|
| **▦ Полиця** | Year (current year default + years with finished books), a Read / Reading / Just own filter, search, cover-grid and list views with 💋 ratings, "year in numbers". No share-to-stories button for now (decision 37). |
| **☺ Клуб** | The next discussion ("Буду 💋" / "Нагадати"), both active readings with their group averages, **the year's book ranking by club rating**. |
| **❤ Читаю** | Current book, percentage, pace tick, the list of members with their pages. A second reading (another group) sits below. |
| **✎ Думки** | Page-anchored notes, your own private note, the locked spoiler block. |
| **••• Ще** | Profile, bingo / wishlist / book gifting, Profile and settings, an **admins-only block** (new reading, members, statistics), donations. |

The admin section is not a separate app but a block inside "Ще" that simply does not render for
non-admins — backed by the server-side check.

**Two parallel readings.** One person can be in both at once; on the "Читаю" tab they stack.
But the groups are isolated from each other: you see progress and thoughts only within your own
reading, even when the other group is reading the same book. Pace is averaged within a reading
too. The reason is simple — the whole point of splitting into groups is that they move at
different speeds, and a merged list would destroy both the pace figure and the spoiler
protection (page 300 in another group must not unlock my spoilers). That is why `notes` hangs
off `participation_id` rather than off the book, and it is deliberate.

### 7.9 Languages

English is the default. The language is a property of the **club**, chosen when the club is
created in the mini app, not a property of the installation. English and Ukrainian ship first.

**How the app locale is resolved.** `user_settings.locale ?? users.language_code ??
clubs.locale ?? 'en'`. The user's own language (chosen in Profile and settings) wins; otherwise
Telegram's `language_code` picks the closest supported language; otherwise the club's language,
then English. The app UI language is therefore a user setting, global across clubs. The
supported codes are `en` and `ua`; a Telegram/ISO `uk` or `uk-UA` input aliases to `ua`, while
the Fluent runtime is loaded under its BCP 47 tag `uk` internally (decision 43).

**Bot messages follow the club locale, always**, even for a member who overrode her own. A
message in the group is read by everyone, so it can only be in one language, and that language
is the club's. The club's locale is chosen when the club is created and is the fallback for
members who have no language of their own yet.

**Time zones.** `clubs.timezone` is the club's wall clock: the server interprets a discussion
time typed in the admin form in this zone. A user's own `user_settings.timezone` only changes
what the app displays for her; the session response carries the effective display zone (user
zone when set, else the club's), while admin forms state the club's zone explicitly. Both must
be one of the rows in `timezones` (`UTC`, `Europe/Kyiv`, `Europe/Berlin`).

**Tooling.** Fluent `.ftl` files in a top-level `locales/`, read by both sides: `fluent.runtime`
on the server, `@fluent/react` in the app. Fluent is worth the small learning curve for one
specific reason: it handles CLDR plural categories. Ukrainian has four (1 книжка, 2 книжки,
5 книжок, 1.5 книжки), and this app counts things on almost every screen — pages, books,
members, days left, thoughts. Hand-rolled interpolation falls apart on exactly this.

We deliberately **do not** use aiogram's built-in i18n utilities, which are gettext-based. The
reason is not that gettext is worse — it handles Ukrainian plurals perfectly well — but that it
would give the project two translation formats, one for roughly fifteen bot strings and another
for several hundred app strings. The built-in middleware's main convenience is picking a locale
from the user's `language_code`, and we are not doing that anyway: our locale comes from the
database, so a small custom middleware is needed either way.

If `fluent.runtime` turns out to be awkward in practice, the fallback is aiogram's gettext for
the bot's handful of strings, with the front end keeping Fluent. Decide that at stage 0, not
later.

Dates, times and numbers go through `Intl` with the resolved locale. Discussion times are
stored as `timestamptz` and rendered in the session's display time zone (the user's own when
set, else `clubs.timezone`); admin forms always say they are entering the club's zone.

**What is translated and what is not.** Interface strings are translated. Everything a person
typed — book titles, authors, notes, group labels, the club's own name — is content and is
shown exactly as entered. A Ukrainian club reading an English book shows the English title on a
Ukrainian screen, and that is correct.

**Consequences for layout.** The mockups were drawn in Ukrainian, and the same strings in
English are usually shorter while in some languages they are considerably longer. Nothing may
depend on a string's length: no fixed-width buttons, no single-line assumptions for labels, and
the layout should survive roughly 30% longer text without breaking. Worth checking the shelf
filter and the bottom tab bar in particular, since those are the tightest.

**This has to be built in from stage 0.** Retrofitting i18n means touching every string in the
project, and the whole point of the staged plan is that each stage is finishable. The first
screen written should already go through the translation function, even while only English
exists.

---

## 8. Stages

The order is chosen so that each stage can be shown to the club for a reaction, rather than
building everything and hoping.

**Stage 0. Skeleton.** Repository, three packages, Postgres, a deploy to the cloud, the bot
answering `/start`. The i18n wiring goes in here too — translation files, the resolution rule,
and every string going through the translation function from the first screen onwards, even
with only English present. Nothing useful yet, but the whole pipe works from Telegram to the
database.
*Done when: tapping the button in the bot opens an empty app showing my name.*

**Stage 1. Authorization and rights.** `initData` validation, user upsert, the chooser, club
creation, invite links, group linking, and membership-based club roles. The admin block renders
selectively from the caller's permissions. *Done when: the admin block is visible to an owner or
moderator and absent from a member, and a member joins a club from an invite link.*

**Stage 2. Books and readings (admin).** The "new reading" form: cover (gallery / camera /
link), book fields, reading window, discussion date, group label. Storing and serving covers.
*Done when: an admin created a reading and everyone can see it.* This stage also covers
**backdated** readings: past dates, ratings, no progress log. That is the path by which the
club's whole pre-app history gets loaded in.

**Stage 3. The heart of the app.** Join a reading, enter a page, see your percentage and
everyone else's. The pace tick. Parallel readings. *Done when: two people can see each other's
progress. From this point the app is already usable.*

**Stage 4. Announcements in the chat.** Generating the announcement image, publishing it to the
club's linked group, the "Читаю 💋" button straight from the chat, the counter in the caption,
`startapp` links. *Done when: an announcement is in the group and someone joined without opening
the app.*

**Stage 5. Thoughts with spoiler protection.** Page- and percent-anchored thoughts keyed by
`(user_id, book_id)`, server-side visible/locked split, the locked placeholder, private
thoughts, edit and delete, the book picker with current readings and shelf, and the history of
past readings with thoughts. Landed on 2026-12-23. *Done when: a note from page 300 is
invisible to someone on page 100, both in the interface and in the API response — with tests
proving no hidden text reaches the client.*

**Stage 6. Shelf and history.** Finishing a reading with a rating, the shelf by year, "year in
numbers", the book ranking, `shareToStory`. Every screen here must look right for readings with
**no progress rows at all** — that is what the imported ones will be. The personal shelf,
shelf API, "year in numbers" and date/time pickers landed on 2026-12-23; `shareToStory` is
deliberately left out for now (decision 37), and the club ranking still belongs to the Club tab
work.

**Stage 7. Discussions and reminders.** Going / not going, cron reminders to the group a day
ahead, `requestWriteAccess` and personal reminders an hour ahead, and the post-discussion
"who came" screen for admins.

**Later, if wanted:** bingo, wishlists, book gifting, a second club, a member ranking (if the
club turns out to want one after all).

Stages 0–3 are the minimum after which the app makes sense. 4–7 turn it into the one that was
drawn.

---

## 9. Left to the builder

- SQLAlchemy 2.0 async with Alembic, or something lighter. Whichever, migrations are versioned
  files in the repository, not hand-applied SQL.
- `uv`, Poetry or pip-tools for dependencies. `uv` is the current default worth trying first.
- Folder structure inside `server/`, routing and state in React.
- The image-resizing library and the one for generating the announcement picture.
- Fly.io or Railway; exactly how Postgres is run.
- Test strategy. The required minimum is tests for the spoiler rule, for `initData` validation,
  and for the development-only fake user being impossible in a production build. All three fail
  quietly.
- Log format and monitoring.
- Whether a staging bot is needed separately from the production one (probably yes — a second
  BotFather token costs nothing).

---

## 10. Decisions I made without separate agreement

Listed so they can be argued with while reading:

1. **FastAPI + aiogram on the server, React on the front end** — the owner's decision,
    overriding my recommendation of TypeScript on both sides. Recorded in section 6 with what
    it costs and how the cost is contained.
2. **TypeScript types generated from OpenAPI**, committed, never hand-edited, regenerated in
   CI. This is what keeps the two-language split from drifting, and it is not optional.
3. **Covers in Postgres**, not in separate storage.
4. **`club_id` everywhere from day one** with a single club.
5. **`progress` as a log**, not a column holding the current page.
6. **Groups as a text label**, with no subgroup table.
7. **The theme is always light**, regardless of the Telegram theme.
8. **Spoilers filtered on the server**, not hidden in the interface.
9. **Stage order**: usefulness at stage 3, chat announcements only at stage 4.
10. **"Нагадати" via `requestWriteAccess`** — the button from the mockup stays, personal
   reminders arrive at stage 7.
11. **Discussion attendance recorded separately from the RSVP**, otherwise the yearly
    statistics lie.
12. **Groups isolated from each other**, even on the same book.
13. **A small `wishes` table** at stage 6, so the "Want to read" filter works without waiting
    for the full wishlist feature. **Superseded by decision 36:** `wishes` was never used and
    migration 0007 replaces it with `user_books`.
14. **Readings and books can be edited and cancelled** — a wrong discussion date is inevitable.
15. **`club_id` added to `attendance` too** — the "everywhere" rule had one exception, which
    was an oversight.

16. **One repository**, with `server/` and `app/` side by side rather than split. Reasoning in
    7.1; it matters more under a two-language stack, not less.
17. **Club-level locale, member-level override**, with Telegram's `language_code` as a hint
    only. The alternative — following each member's phone language automatically — makes two
    people in one club see different words for no visible reason.
18. **Fluent rather than a simpler i18n format**, because Ukrainian plural categories appear on
    nearly every screen and that is where hand-rolled solutions break.
19. **i18n lands at stage 0**, not later. Retrofitting it touches every string in the project.
20. **`clubs.timezone` added** alongside the locale. Going multilingual implies going
    multi-region, and discussion times were the one place where that was silently assumed away.

### Four decisions I made instead of an answer — each reversible with one word

21. **Progress stored as a percentage, entered as pages.** Because audio and e-books otherwise
    break the spoiler protection. If the club reads paper only, the `raw_*` columns simply go
    unused; nothing needs removing.
22. **The yearly ranking is of books, not of members.** The mockup had a list of members with
    ninth place highlighted; in a circle of thirty friends a table showing who read the least
    can sour the mood more than it amuses, and a club book ranking is more interesting anyway.
    **This is the only change visible in the approved mockups.** Personal numbers stay, but only
    in your own profile. Say "bring the member ranking back" and it returns, together with a way
    to opt out of it.
23. **The club's old history gets imported.** The path for it appears at stage 2 and can be
    filled in gradually. Without it the shelf and "year in numbers" stay empty until roughly
    next December — and that is two screens out of five.
24. **No deadline, the stage order stays.** If a January round is meant to run in the app, say
    so: the first reading then gets entered directly in the database by hand, the stage 2 admin
    form moves later, and usefulness arrives a week or two sooner.

### Onboarding, added 2026-12-22

25. **The bot is standalone; clubs are created in the mini app.** Adding the bot to a group is a
    silent install record only — no message, no club, no language question. A club starts from
    the app, and its group is linked later by an admin. Re-adding a removed bot is silent, and
    a club's link survives the removal so announcements simply pause.
26. **Access is the `club_members` row, not Telegram group membership.** Joining is an invite
    code (a bearer capability behind `startapp=join_<code>` or `?join=<code>`); creating a club
    is open to any signed-in user and makes the creator `clubs.owner_id`.
27. **Rights are membership roles, not Telegram status.** `club_members.role` is
    `owner | moderator | member`; `clubs.owner_id` is the source of truth for ownership.
    Telegram is consulted only when linking a group, to check that the caller's linked Telegram
    account administers that chat.
28. **One chat maps to at most one club** (`clubs.tg_chat_id` unique). The mini app cannot
    enumerate a person's chats, so linkable groups are the bot's active installations filtered
    by Telegram's admin answer for the caller.
29. **A club's language and time zone are chosen at creation** in the mini app, not by a bot
    message when the bot joins a group.
30. **Time zones are a fixed dictionary of three** — `UTC`, `Europe/Kyiv`, `Europe/Berlin` —
    served by `GET /api/timezones` and validated on the server. Adding a zone is a migration
    row, not a free-text field.
31. **User preferences are a global key-value table** (`user_settings`, JSONB values) rather
    than columns on `users` or `club_members`: settings like locale and timezone are per person
    across all her clubs, and new settings need no migration. Name is structured as
    `users.first_name` / `users.last_name`, not a free-form display-name setting.
32. **The app UI language is a user setting; the club language stays for announcements.** The
    old per-club member override (`club_users.locale` in its earlier form) moved into
    `user_settings.locale` and was dropped.
33. **The user's time zone is for display only.** Scheduling and announcement times use the
    club's time zone; the user's zone overrides only what she sees.
34. **The Club tab starts as a header and the admin settings entry.** The full mockup screen
    (next discussion, active readings, yearly ranking) needs APIs that do not exist yet, so it
    arrives later. Club settings moved there from More; More keeps the new-reading entry and
    gains Profile and settings for everyone.
35. **The club switcher is a header pill opening a bottom sheet** (clubs + Create a club), and
    Profile and settings also has a way back to the chooser. Switching resets to the Reading
    tab.

### Shelf and date entry, added 2026-12-23

36. **The shelf is private per member within a club, stored in `user_books`.** Statuses are
    `read`, `reading` and `own` ("Прочитано / Читаю / Є просто"). Club-reading joins and
    finishes sync to it, existing participations are backfilled, and the endpoints live under
    `/api/books` rather than `/api/shelf`. Adding/editing/removing a shelf entry is always hers;
    editing the book's own details requires that she added it and no club reading uses it.
    Covers of shelf-only books are visible only to their owner, members whose shelf includes
    them, or when a club reading uses them.
37. **No stories-sharing card for now.** The "year in numbers" card shows the stats and busiest
    month in place; sharing it as an image/button waits for a later decision.
38. **Date and time fields are reusable bottom-sheet pickers.** `DateField`, `TimeField` and
    `DateTimeField` use `react-day-picker` and `date-fns` (English and Ukrainian locales), with
    month navigation, Today/Clear, Escape to close, and plain `YYYY-MM-DD` / `HH:MM` wall-clock
    strings — no timezone conversion in the browser. The new-reading form and the shelf editor
    use them instead of plain date/time inputs.
39. **Tabs follow the mockup order and count:** Shelf, Club, Reading, Thoughts, More. The
    Thoughts tab landed on 2026-12-23 with a book switcher, `Only mine / All thoughts`
    (default mine), server-filtered cards, the locked spoiler block, add/edit/delete sheets,
    the shelf picker, and the history of past readings with thoughts; switching clubs still
    resets to Reading.
40. **The Shelf year selector offers the current year (default) plus years with finished books.**
    `GET /api/books` returns `years`: the distinct `finished_on` years of the caller's `read`
    entries, newest first. The current year is always included even with no data, so a year
    with no finished books can still be selected and its zero statistics shown.
41. **One date/time stack for every UI field.** Every date/time input uses the shared
    bottom-sheet `DateField`, `TimeField` and `DateTimeField` built on `react-day-picker` and
    `date-fns` (decision 38), with the shared en/ua locale helper in `app/src/ui/date.ts`.
    Do not add another picker library or fall back to native date/time inputs; plain date
    labels use the same `date-fns` setup.
42. **Thoughts belong to `(user_id, book_id)` with server-side visible/locked responses.**
    `notes` stores `club_id` as origin, `raw_value`/`raw_unit` (`page` or `percent`) and the
    canonical `pct`; migration 0009 moved it off `participation_id`. Access to a book in the
    current club is via a joined non-cancelled reading or a shelf entry; the spoiler rule uses
    effective progress across all clubs (max latest progress, 100 on finish or shelf `read`).
    Hidden thoughts never appear in any response, not even as ids or authors; `/notes/locked`
    returns only count and range.
43. **The Ukrainian locale code is `ua`, not `uk`.** Fluent bundles stay `en.ftl` and
    `ua.ftl`; stored values (`clubs.locale`, `user_settings.locale`) and API values use `ua`
    (migration 0008 rewrote existing `uk` rows). Telegram/ISO inputs that send `uk` or
    `uk-UA` are aliased to `ua`; the Fluent runtime and `Intl`/`date-fns` under the hood still
    receive the BCP 47 form `uk` where their libraries require it.

### Browser access and account identity, added 2026-12-23

44. **A person is one global `users` row; sign-in identities are separate provider rows.**
    `external_providers` holds `telegram` and `email` identities (`provider`, `ext_id`, and for
    email `password_hash` / `verified_at`). Telegram and browser users are the same account when
    both identities are linked, so clubs, roles, shelf and thoughts follow the person.
45. **The access JWT carries only the user id.** It lasts seven days and contains no club, role
    or provider. Club-scoped requests send `X-Club-Id`; the server checks `club_members` on every
    request. Browser clients keep the JWT in storage and rotate an HttpOnly refresh-session
    cookie; Telegram clients can post fresh `initData` on the next entry.
46. **Club rights are membership roles, not Telegram status.** `club_members.role` is
    `owner | moderator | member`; `clubs.owner_id` is the source of truth for ownership and the
    owner row mirrors it. `getChatMember` is used only when linking a group, to check that the
    caller's linked Telegram identity administers that chat.
47. **Registration is open by default and email is verified through SMTP.** One-time secrets are
    stored only as hashes and answer with a six-digit code and a one-time link. Password reset
    invalidates every access token (`users.tokens_valid_after`) and refresh session. Unauthenticated
    auth paths are rate limited in process.
48. **Email and Telegram can be linked, but accounts are never merged automatically.** A signed-in
    account can add an email (verified by code/link) or request a one-time Telegram deep link. If
    the other identity already belongs to a different user, the link is refused with 409.

### The 💋 rating

One to five, **optional** — a book can be closed without a rating, otherwise some people simply
will not tap "finished". The shelf shows your own rating; the club average belongs with the
later club statistics screens.
