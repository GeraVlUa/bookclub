# Project context

## What this is

A Telegram bot and mini app for a real book club — **Пліткарський 💋 Книжковий Клуб**
(@bookclub_gossip), around 30 members. The club reads in rounds: a week or a month per book,
sometimes two books at once for different groups, with an online discussion at the end of each
round.

The app gives what the group chat cannot: seeing your own progress next to the progress of
everyone reading the same book, and leaving thoughts about a book without spoiling it for
whoever has not got there yet.

## Status as of 23 December 2026

**The app works end to end through stage 3 and stage 5, plus the personal Shelf tab, reusable
date/time pickers, browser email/password access and membership-based club roles.** Backend and
frontend are implemented and tested: Telegram `initData` session and browser login/register,
chooser, club creation (any signed-in user becomes `clubs.owner_id`), invite links for Telegram
and browser, club settings, member management and ownership transfer, linking a Telegram group,
readings, progress, covers, the private shelf (`/api/books`: statuses `read / reading / own`,
search/filter, list and cover views, add/edit/remove, club-reading sync and backfill, and "year
in numbers" stats), and Thoughts (`/api/notes/contexts`, visible/locked notes, page/percent
anchors, private thoughts, book/shelf pickers and history). Identity is provider-based:
`users` is the global person, `external_providers` holds Telegram and email identities, and the
access JWT carries only `user_id` for seven days. Club context is `X-Club-Id`, checked against
`club_members` on every request. Browser sessions rotate an HttpOnly refresh cookie; email
verification and password reset use SMTP. Rights are `owner | moderator | member`, with
`clubs.owner_id` as the ownership source of truth; Telegram is consulted only when linking a
group. The app shell has a fixed five-tab bar in mockup order (Shelf, Club, Reading, Thoughts,
More), a header club switcher, Profile and settings (first/last name, language, time zone) for
every user, and a time zone dictionary (`UTC`, `Europe/Kyiv`, `Europe/Berlin`). Stages 4 and 7,
and the remaining stage 6 club screens (book ranking, share-to-story deliberately omitted for
now) remain. The Ukrainian locale code is `ua` everywhere (`locales/ua.ftl`, API, database;
migration 0008 rewrote stored `uk`), with `uk`/`uk-UA` inputs aliased to `ua` and mapped to
BCP 47 `uk` only at Fluent/`Intl` edges.

Onboarding, settled 2026-12-22: the bot is standalone — adding it to a group only records the
install silently, and removing it only marks the installation removed (the club keeps its
`tg_chat_id` link and announcements pause). Clubs are created in the mini app, members join by
invite link (`startapp=join_<code>`), and the club is linked later to a group the bot is in.
Access is the `club_members` row; rights are `owner | moderator | member`, with `clubs.owner_id`
as the ownership source of truth. Telegram `getChatMember` is used only to check that a linked
Telegram identity administers a group being linked to a club. See design doc section 7.3 and
decisions 25–29, 44–48.

Decisions recorded earlier:

- **`fluent.runtime` or gettext for the bot's strings** — **decided: keep `fluent.runtime`**
  (2026-12-18, stage 0). Ukrainian's `one / few / many / other` categories all render correctly,
  including fractions, so the gettext fallback is not needed and the project keeps one translation
  format. Two warts to know about: Fluent returns errors in a list rather than raising, so `t()`
  raises on them itself, and listing a bundle's message ids needs the private `_messages`
  attribute.
- **Which host** — *deliberately deferred by the owner.* Local work runs in Docker and is
  tested through a tunnel (`cloudflared` or `ngrok`, either is fine). `docs/deployment.md` holds
  the options, including the free path, for when it is worth deciding. Do not pick one early,
  and do not add provider-specific configuration to the repository.
- **Personal shelf** — **decided: private `user_books` under `/api/books`** (2026-12-23).
  Statuses are `read / reading / own`; joining/finishing a club reading syncs to it and
  migration 0007 backfills existing participations. The shelf endpoints do not live under
  `/api/shelf`; shelf-only covers are private to their owner and club-reading members. No
  share-to-stories card for now.
- **Date and time entry** — **decided: bottom-sheet pickers** (2026-12-23). `DateField`,
  `TimeField` and `DateTimeField` use `react-day-picker` + `date-fns` with en/ua locales and
  return plain `YYYY-MM-DD` / `HH:MM` wall-clock strings with no timezone conversion. All
  date/time fields and date labels use this one date stack (`app/src/ui/DateField.tsx` and
  `app/src/ui/date.ts`); do not add another picker library or native date/time inputs.
- **Shelf years** — **decided: current year plus years with finished books** (2026-12-23).
  `/api/books` returns `years` (distinct `finished_on` years of the caller's `read` entries),
  and the selector always includes the current year as default even when it has no data, so an
  empty year's statistics can still be checked.
- **Thoughts** — **decided: keyed by `(user_id, book_id)`, split visible/locked endpoints,
  server-filtered** (2026-12-23). `notes` moved off `participation_id` (migration 0009);
  `club_id` is origin only. Visible notes come from `/api/books/{book_id}/notes`
  (`scope=mine` default or `all`), hidden summaries from `/notes/locked` (count + range, never
  text, authors or ids). Access needs a joined non-cancelled reading or shelf entry in the
  current club; effective progress is the max latest progress across non-cancelled readings in
  all clubs, 100 on finish or shelf `read`. Private thoughts of others are never returned or
  counted.
- **Locale code `ua`** — **decided: `ua` everywhere, `uk` aliased at input** (2026-12-23).
  Files, API values and stored values use `ua`; migration 0008 rewrote existing `uk` rows.
  Fluent and `Intl`/`date-fns` still receive BCP 47 `uk` internally (`server.i18n` and
  `app/src/i18n.ts` map it).
- **Browser access and identity** — **decided: one global user, separate providers, user-only JWT**
  (2026-12-23). `external_providers` holds Telegram and email identities; the access JWT contains
  only `user_id` and lasts seven days; club context is `X-Club-Id` and membership is checked per
  request. Browser clients keep the JWT in storage and rotate an HttpOnly refresh cookie. Email
  verification/reset uses SMTP; registration is open by default. Accounts are never merged
  automatically when linking an identity that already belongs to another user.
- **Club rights** — **decided: membership roles, not Telegram status** (2026-12-23).
  `club_members.role` is `owner | moderator | member`; `clubs.owner_id` is the source of truth.
  `getChatMember` remains only for verifying that a linked Telegram identity administers a group
  being linked.

When the status changes, update this section first — it is the most important one here.

## Where things are

| Path | What it is |
|---|---|
| `docs/superpowers/specs/2026-12-18-bookclub-design.md` | **The main document.** Schema, API, access control, stages, and every decision with its reasoning. Read it before doing anything. |
| `docs/local-dev.md` | How to run and test locally: the tunnel for the mini app, Postgres in Docker, two bots, debugging inside Telegram. |
| `docs/structure.md` | The file tree, what each package may import, and which three files carry the silent-failure invariants. |
| `docs/deployment.md` | What production looks like: one container plus Postgres, webhook vs page load, environment variables, backups, cost. |
| `docs/mockups/all-screens.html` | Five app tabs plus the admin section. The approved look. |
| `docs/mockups/admin-add-book.html` | The new-reading form and the chat announcement. |
| `docs/mockups/home-gossip.html` | Light and dark themes side by side. |
| `docs/mockups/home-directions.html` | Archive: two early directions predating the club's identity. Not chosen. |

The mockups open with a double click, no server needed. Markup can be lifted from them
directly — it is working HTML, not pictures.

## Decisions that must not be broken quietly

Each has a reason recorded in the design doc. If one seems worth changing, read the reason
first, then ask the owner.

1. **Club rights come from membership roles, not Telegram status.** `club_members.role` is
   `owner | moderator | member`, and `clubs.owner_id` is the source of truth for ownership.
   `getChatMember` is used only when linking a group, to check that the caller's linked Telegram
   identity administers that chat. Do not reintroduce Telegram-derived app admin rights.
2. **Spoiler filtering happens on the server.** Hidden text must never reach the client at all.
   Hiding it in the interface is not filtering.
3. **Every club-scoped table carries `club_id`**, even with one club. It is preparation for
   several. The deliberately global exceptions are identity and account tables: `users`,
   `external_providers`, `timezones`, `user_settings`, `auth_sessions`, `auth_tokens` and
   `chat_installations`.
4. **Progress is stored as a percentage** but entered and displayed as pages. Because of audio
   and e-book editions.
5. **Groups are isolated from each other**, even when reading the same book.
6. **Covers live in Postgres**, not in separate storage.
7. **The app theme is always light**, regardless of the Telegram theme.
8. **The app is not a reader.** There is no book text; progress is typed by hand.
9. **English is the default locale.** The app UI language is a user setting, global across
   clubs: `user_settings.locale ?? linked Telegram language_code ?? clubs.locale ?? 'en'`. The
   club keeps its own locale for bot messages, because a group message is read by everyone, and
   as the fallback. User preferences (`locale`, `timezone`) live in the key-value
   `user_settings` table; the person's name is structured as `users.first_name` /
   `users.last_name`, not a display-name setting. The user's time zone is for display only; the
   club's time zone is what the server uses for scheduling and announcements.
10. **Every user-visible string goes through the translation function**, from the first screen
    written. Retrofitting i18n means touching the whole project.
11. **The development fake user exists only in `development`.** Gated by two conditions at once
    (`ENV` and an explicit variable), checked in one place, `server/auth/dev_user.py`. It is the
    one deliberate authorization bypass in the project and must be covered by a test.

## Telegram constraints, verified against the documentation

- The bot **cannot enumerate group members**, only check one specific person. The app's member
  list therefore comes from `club_members`, not Telegram: a member appears in the database when
  she opens the app or joins by invite code.
- The club lives in an **ordinary group**, not a channel. The bot must be an admin there.
- `web_app` buttons work **only in a private chat**. In the group, the announcement carries a
  plain `url` button to `https://t.me/<bot>/<app>?startapp=reading_<id>`.
- The appearance of the bot's messages in a chat **cannot be customized**. Branding in the chat
  is carried by images. Inside the mini app the opposite is true: everything is customizable.

## Committing and pushing

**Commit only. Do not push unless the owner explicitly asks to push in that turn.**

- When the owner says to commit, run `git commit` and stop there — no `git push`.
- Push only when asked to push (or when a request explicitly includes pushing).
- The branch history is shared once pushed, so no rebasing, squashing, amending or
  force-pushing unless the owner asks for it.
- Merging stays the owner's: never merge, and never enable auto-merge.

## How to work here

- **Documentation, code, comments and commit messages are in English.**
- **The product is multilingual, English by default.** English and Ukrainian ship first; the
  club picks its language when the club is created in the mini app. Translation files are Fluent `.ftl` in a
  top-level `locales/`, read by the server (`fluent.runtime`) and the app (`@fluent/react`).
  Fluent is there for Ukrainian plural categories, which appear on almost every screen.
  aiogram's own gettext-based i18n is deliberately not used — one format, not two.
- **Content is never translated.** Book titles, authors, notes, group labels and the club's own
  name are shown exactly as entered. Only interface strings are translated.
- **Nothing may depend on string length.** The mockups were drawn in Ukrainian; other languages
  run longer. No fixed-width buttons, no single-line assumptions.
- Stack: **FastAPI + aiogram + APScheduler + Postgres** on the server, **React + Vite** for the
  mini app. One repository, one process, one container. The owner chose Python over an
  all-TypeScript stack; design doc section 6 records what that costs and how it is contained.
- **`app/src/api/types.ts` is generated** from the server's OpenAPI schema by
  `openapi-typescript`. Committed, never hand-edited. CI regenerates it and fails if the result
  differs — that check is the only thing stopping the two languages from drifting apart.
- Required tests once there is code: the spoiler rule, `initData` validation, and the fake user
  being impossible in production. All three fail quietly — they live in `server/api/notes.py`,
  `server/auth/init_data.py` and `server/auth/dev_user.py`.
- Local runs: the bot uses long polling (no public URL needed), the mini app needs a tunnel
  because Telegram requires HTTPS. Details in `docs/local-dev.md`.
- The mockups are the source of truth for the look. Departing from them is allowed, but
  deliberately and out loud.
