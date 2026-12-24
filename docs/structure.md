# File structure

A sketch, not a contract. Folder layout inside `server/` is the builder's call — what matters
is the split, the generated boundary between the two languages, and where the load-bearing
pieces live.

```
bookclub/
├── pyproject.toml              server dependencies (uv)
├── alembic.ini
├── docker-compose.yml          Postgres and the app for local dev
├── infrastructure/
│   └── python.Dockerfile       builds the app, copies it into the Python image
├── .env                        secrets, never committed
│
├── locales/                    read by BOTH sides — the only genuinely shared thing
│   ├── en.ftl
│   └── ua.ftl
│
├── server/                     Python: FastAPI + aiogram + APScheduler, one ASGI app
│   ├── main.py                 the app, routes in order, lifespan, static mount
│   ├── config.py               settings from the environment
│   ├── i18n.py                 Fluent bundles, user setting → Telegram → club → en
│   ├── schemas/                Pydantic — the source of the OpenAPI schema
│   │   ├── reading.py
│   │   ├── progress.py
│   │   ├── participation.py
│   │   ├── book.py
│   │   ├── shelf.py
│   │   ├── auth.py
│   │   └── user.py
│   ├── auth/
│   │   ├── init_data.py        Telegram signature validation  ← needs a test
│   │   ├── membership.py       Telegram chat-admin check for group linking only
│   │   ├── passwords.py        Argon2id hashing
│   │   ├── tokens.py           user-only JWT, refresh/one-time secrets
│   │   ├── permissions.py      club role → permission matrix
│   │   ├── rate_limit.py       in-process auth rate limiting
│   │   ├── email.py            email normalization
│   │   ├── mail.py             SMTP sending
│   │   └── dev_user.py         fake Telegram user, development only ← needs a test
│   ├── api/
│   │   ├── session.py          Telegram initData and browser session restore
│   │   ├── auth.py             email/password, verification, reset, refresh, linking
│   │   ├── timezones.py        GET /api/timezones dictionary
│   │   ├── users.py            profiles, settings, email/Telegram link requests
│   │   ├── clubs.py            create, join, settings, members, ownership, link/unlink group
│   │   ├── readings.py         join, progress, finish
│   │   ├── notes.py            the spoiler filter            ← needs a test
│   │   ├── home.py             active readings + progress
│   │   ├── books.py            covers (GET /api/books/{id}/cover), privacy-gated
│   │   ├── shelf.py            the member's shelf under /api/books
│   │   └── admin/              books, readings, announce, attended, stats
│   ├── bot/
│   │   ├── bot.py              Bot and Dispatcher instances
│   │   ├── webhook.py          FastAPI route → dispatcher.feed_update
│   │   ├── handlers.py         /start, /help in private chat
│   │   ├── setup.py            silent group install/remove registry
│   │   ├── announce.py         renders the image, posts it; NotLinkedError
│   │   └── callbacks.py        the join button in the chat
│   ├── db/
│   │   ├── models.py           SQLAlchemy
│   │   ├── session.py
│   │   ├── migrations/         Alembic
│   │   └── queries/            clubs.py, installations.py, users.py, auth.py, settings.py,
│   │                             readings.py, progress.py, shelf.py, notes.py
│   └── cron/reminders.py       APScheduler jobs
│
└── app/                        TypeScript: React + Vite, its own package.json
    ├── index.html              loads telegram-web-app.js from telegram.org
    ├── vite.config.ts
    └── src/
        ├── main.tsx
        ├── telegram.ts         WebApp wrapper: theme colors, BackButton, haptics, start_param
        ├── i18n.ts             the same .ftl files, through @fluent/react
        ├── session.tsx         chooser → create/join → club-scoped session
        ├── api/
        │   ├── types.ts        GENERATED from OpenAPI — never edit by hand
        │   └── client.ts       typed fetch built on those types
        ├── onboarding/         Chooser (clubs + create), ClubCreate
        ├── tabs/               Shelf, Club (header + admin entry), Reading, Notes
                                (+ NoteEditor sheets), More, UserSettings
        ├── admin/              rendered only for admins; ClubSettings, ClubLinkGroup,
                                NewReading, CoverPicker
        └── ui/                 progress bar with the pace tick, cover, rating, DateField /
                                TimeField / DateTimeField, date.ts (shared date-fns locale
                                and formatting), SessionGate, ClubSwitcher, useTimezones
```

## The seam between the two languages

There is exactly one, and it is generated rather than maintained:

```
server/schemas/*.py   ──FastAPI──▶   openapi.json   ──openapi-typescript──▶   app/src/api/types.ts
     Pydantic                                                                    TypeScript
```

Rules that make this safe:

- `app/src/api/types.ts` is **committed and never hand-edited**. A header comment should say so.
- Regeneration runs in CI, and CI fails if the committed file differs from the generated one.
  Without that check the whole scheme degrades into hope.
- Nothing else crosses. `app/` never reaches into `server/`, and the server knows nothing about
  the front end beyond serving its files.

The practical payoff: rename a field in a Pydantic model and the app stops compiling, instead
of rendering `undefined` in someone's Telegram.

## Where the invariants live

Several files carry rules that fail silently, and all are named above:

- `auth/init_data.py` — if Telegram signature validation is wrong, anyone can be anyone.
- `auth/dev_user.py` — if the development gate leaks into production, the same is true.
- `auth/tokens.py` and `api/deps.py` — if the user-only JWT, `X-Club-Id` or membership check is
  wrong, one account can reach another's club.
- `auth/passwords.py` — if hashing or verification is wrong, passwords are weak or unverifiable.
- `auth/permissions.py` — if the role matrix is wrong, a member can become an owner or moderator.
- `api/notes.py` — if the spoiler filter runs in the wrong place, spoilers reach the client
  even when the interface hides them.

They are the first things to test and the last things to refactor casually.
