# bookclub

A Telegram bot and mini app for a book club: shared readings, every member's progress visible
to the others, thoughts about a book without spoilers, and a history of the club's year.

Built for **Пліткарський 💋 Книжковий Клуб**, a community of about thirty readers who read in
rounds and meet online to discuss.

The app ships in Ukrainian; the repository is documented in English.

## What it does

- **Shared reading.** Join a book, mark your page, see where the rest of the group is. The
  progress bar carries a pace tick showing the club average, so it is obvious when you fall
  behind.
- **Two readings at once.** Different groups can read different books in parallel.
- **Thoughts without spoilers.** A note is anchored to a page, and you only see the ones that
  do not run ahead of you. The rest appear as a placeholder: you can tell something is there,
  but not what.
- **Planning for admins.** A new book, a reading window, a discussion date — and an
  announcement posted to the chat with one button, which members can join without even opening
  the app.
- **Club history.** A shelf of past reads by year, the year's books ranked by club rating, and
  a "year in numbers" summary with a share-to-stories button.

Admin rights come from the Telegram group itself — there are no separate logins and no user
management.

## Status

Design is approved, code has not started. The full description of the system is in the
[design doc](docs/superpowers/specs/2026-12-18-bookclub-design.md) and the work is broken down
in the [stages 0–3 plan](docs/superpowers/plans/2026-12-18-bookclub-stages-0-3.md). The mockups
of every screen are in [docs/mockups](docs/mockups) (they open straight in a browser), local
setup is described in [docs/local-dev.md](docs/local-dev.md), and the production shape is in
[docs/deployment.md](docs/deployment.md).

## Stack

[FastAPI](https://fastapi.tiangolo.com) for the API and [aiogram](https://aiogram.dev) for the
bot, running as one ASGI application with APScheduler for reminders, backed by Postgres. React
+ Vite for the mini app, with its request and response types generated from the server's
OpenAPI schema.

One repository, one process, one container.
