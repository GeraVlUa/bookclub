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
│   └── uk.ftl
│
├── server/                     Python: FastAPI + aiogram + APScheduler, one ASGI app
│   ├── main.py                 the app, routes in order, lifespan, static mount
│   ├── config.py               settings from the environment
│   ├── i18n.py                 Fluent bundles, member → club → en
│   ├── schemas/                Pydantic — the source of the OpenAPI schema
│   │   ├── reading.py
│   │   ├── note.py
│   │   └── member.py
│   ├── auth/
│   │   ├── init_data.py        signature validation          ← needs a test
│   │   ├── membership.py       get_chat_member + 5 min cache
│   │   └── dev_user.py         fake user, development only   ← needs a test
│   ├── api/
│   │   ├── session.py          initData → JWT
│   │   ├── readings.py         join, progress, finish
│   │   ├── notes.py            the spoiler filter            ← needs a test
│   │   ├── shelf.py
│   │   ├── covers.py
│   │   └── admin/              books, readings, announce, attended, stats
│   ├── bot/
│   │   ├── bot.py              Bot and Dispatcher instances
│   │   ├── webhook.py          FastAPI route → dispatcher.feed_update
│   │   ├── setup.py            added to group → language and timezone
│   │   ├── announce.py         renders the image, posts it
│   │   └── callbacks.py        the join button in the chat
│   ├── db/
│   │   ├── models.py           SQLAlchemy
│   │   ├── session.py
│   │   ├── migrations/         Alembic
│   │   └── queries/            readings.py, progress.py, notes.py, stats.py
│   └── cron/reminders.py       APScheduler jobs
│
└── app/                        TypeScript: React + Vite, its own package.json
    ├── index.html              loads telegram-web-app.js from telegram.org
    ├── vite.config.ts
    └── src/
        ├── main.tsx
        ├── telegram.ts         WebApp wrapper: theme colors, BackButton, haptics
        ├── i18n.ts             the same .ftl files, through @fluent/react
        ├── api/
        │   ├── types.ts        GENERATED from OpenAPI — never edit by hand
        │   └── client.ts       typed fetch built on those types
        ├── tabs/               Reading, Shelf, Club, Notes, More
        ├── admin/              rendered only for admins
        └── ui/                 progress bar with the pace tick, cover, rating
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

Three files carry rules that fail silently, and all three are named above:

- `auth/init_data.py` — if signature validation is wrong, anyone can be anyone.
- `auth/dev_user.py` — if the development gate leaks into production, the same is true.
- `api/notes.py` — if the spoiler filter runs in the wrong place, spoilers reach the client
  even when the interface hides them.

They are the first things to test and the last things to refactor casually.
