# Local development

Written for someone who has not built a Telegram bot before. There is no code yet — this
describes how it will work, so stage 0 holds no surprises.

## The thing to understand first

The project has two halves, and **they have different requirements for running locally.**

**The bot is just a program on your laptop.** It needs no public address. There are two ways to
receive updates from Telegram: a *webhook* (Telegram calls you) and *long polling* (your
program asks Telegram "anything new?" in a loop). Locally, use long polling —
`dp.start_polling(bot)` — and the bot is alive in your test chat with no domain, no
certificates and no tunnel. Production switches to a webhook route, which is a few lines of
change.

**The mini app is a web page loaded by the Telegram client.** And here is the catch: Telegram
requires a public **HTTPS** address. It cannot open your `http://localhost:5173`, because
"localhost" on a phone means the phone itself, not your laptop.

So the problem is neither Docker nor the bot. It is exactly one thing: **how to show Telegram a
page that runs on your machine.** A tunnel solves it.

## The tunnel

A tunnel gives you a public HTTPS link pointing at your local port. Two options:

```bash
cloudflared tunnel --url http://localhost:5173
```

```bash
ngrok http 5173
```

`cloudflared` is the one to prefer: free, no account, no session time limit. Either prints an
address like `https://random-words-1234.trycloudflare.com` — that is what the bot needs
registered as the mini app URL.

The annoyance to live with: **every tunnel restart gives a new address**, and it has to be
re-entered in BotFather each time. So avoid restarting the tunnel without reason — it can hang
around for days while you edit code.

## One-time setup

1. **Create two bots** in [@BotFather](https://t.me/BotFather): production and test. The second
   token costs nothing, while confusing "I'm testing" with "the club can see this" costs a lot.
   Name the test one clearly, something like `bookclub_dev_bot`.
2. **Make your own test group** in Telegram, add the test bot to it as an admin, and invite a
   couple of friends. The club's real chat is not for experiments.
3. **Register the mini app:** `/newapp` in BotFather, attached to the test bot, pointing at the
   tunnel address. That produces a link like `t.me/bookclub_dev_bot/app`.
4. **Put the tokens in `.env`**, which is in `.gitignore` and never reaches git.

## What goes in Docker and what does not

Docker belongs here, but not for everything. The split:

**In Docker: Postgres.** A database in a container is unambiguously good — nothing to install
on macOS, the same version as production, and `docker compose down -v` wipes everything for a
clean start in a second.

**Outside Docker: the application itself, while you are writing it.** The reason is hot reload.
Once the code lives in a container, every edit means a rebuild, and the "change a line, see the
result" loop stretches from half a second to half a minute. For development that is fatal.

A container for the application is still needed — not for daily work, but to verify the build
before deploying and to have something deployable. So in the compose file it sits behind a
profile that does not come up by default.

Here is what that will look like (to be created at stage 0; shown now so it is not a surprise):

```yaml
# docker-compose.yml
services:
  db:
    image: postgres:17-alpine
    environment:
      POSTGRES_USER: bookclub
      POSTGRES_PASSWORD: local
      POSTGRES_DB: bookclub
    ports: ["5432:5432"]
    volumes: ["pgdata:/var/lib/postgresql/data"]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U bookclub"]
      interval: 5s

  # Only comes up explicitly: docker compose --profile full up
  # Day-to-day development runs without it.
  app:
    profiles: ["full"]
    build: .
    env_file: .env
    ports: ["3000:3000"]
    depends_on:
      db: { condition: service_healthy }

volumes:
  pgdata:
```

## What an ordinary day looks like

Four terminals, and then you just write code:

```bash
docker compose up -d db
```

```bash
cloudflared tunnel --url http://localhost:5173
```

```bash
uv run uvicorn server.main:app --reload
```

```bash
cd app && npm run dev
```

The Python side carries the API and the bot on long polling, reloading itself on save. Vite
serves the front end with hot reload on 5173 and proxies `/api` through to uvicorn, so the
tunnel only needs to point at Vite. Edit either side and the change is live.

In production these are one process; locally they are two, because that is what buys hot
reload on both sides at once.

## The front end without Telegram

Most of the time it is easier to look at the layout in a plain browser, without a phone in
hand. But outside Telegram there is no `initData`, so the server does not know who you are and
everything falls over.

The answer is a fake profile in development mode. Enabled **only** when `ENV=development`
**and** `.env` explicitly sets `DEV_FAKE_USER=...`. Both conditions, every time, checked in one
place — `server/auth/dev_user.py`.

This is the one place where we deliberately bypass authorization, so it needs:

- a test proving that with `ENV=production` the fake user **never** works, whatever the other
  environment variables say;
- a comment in the code saying this is a hole and it is intentional.

You still have to check in real Telegram, because only there do you see real `themeParams`,
safe areas, how the back button behaves, and how the app feels in the hand. The rule is simple:
build the layout in a browser, **verify in Telegram before calling it done.**

## When something breaks inside Telegram

Telegram has a debug mode for mini apps; since November 2024 it works fully on iOS as well. It
is switched on in the client settings and gives an ordinary console inside the webview.
Without it, debugging on a phone turns into guesswork.

On Telegram Desktop it is simpler still: open the app, right-click, and there is the inspector,
the same one as in Chrome.

## Common traps

**"The bot does not answer in the group."** By default bots in groups do not see every message,
only the ones addressed to them. If the bot needs to see everything, turn off privacy mode in
BotFather. We probably will not need that — the bot reacts to buttons, not to conversation.

**"The app opens blank."** Almost always the tunnel: it either died or changed address while
BotFather still holds the old one.

**"Works in the browser, breaks in Telegram."** Almost always `initData` — a fake user in the
browser, a real one in Telegram, and expectations diverged somewhere.

**"I deployed, but Telegram still shows the old version."** The webview cache. Check that
`index.html` goes out with `Cache-Control: no-store` — see `docs/deployment.md`. To force a
reload while testing, clear the client's cache from Telegram's own settings; a hard refresh in
the browser proves nothing about the webview.

**"The two bots got mixed up."** If the test and production tokens live in the same `.env`,
sooner or later a test message lands in the club chat. Keep `.env` and `.env.production`
separate, and preferably do not keep the production token on the development machine at all.
