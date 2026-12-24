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
4. **Create your `.env`** with `make env`, which copies `.env.example` to `.env` if it does not
   exist yet, then fill in the values described under [The `.env` file](#the-env-file). `.env`
   is in `.gitignore` and never reaches git.

## The `.env` file

`make env` copies `.env.example` to `.env` if the file is absent and never overwrites an existing
one. `.env` is in `.gitignore`; nothing in it reaches git. After editing `.env`, run `make
restart` so the containers are recreated with the new values. To rotate `WEBHOOK_SECRET` or
`JWT_SECRET` later, run `make webhook-secret`, `make jwt-secret` or `make secrets`, then `make
restart`.

The values you have to supply for local development:

- **`ENV=development`** — selects development behaviour, including the fake user gate below.
- **`BOT_TOKEN`** — the test bot's token from BotFather.
- **`WEBHOOK_SECRET`** — at least 16 characters, for example `openssl rand -hex 24`. The app
  refuses to boot while it is still `CHANGEME` or too short.
- **`PUBLIC_URL`** — the tunnel's HTTPS address.
- **`JWT_SECRET`** — at least 32 characters, for example `openssl rand -hex 32`. It signs
  seven-day user JWTs and hashes refresh/one-time secrets; the app refuses to boot while it is
  still `CHANGEME` or too short.
- **SMTP (optional locally)** — `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`,
  `SMTP_FROM`, `SMTP_START_TLS`, `SMTP_SSL`. Browser registration and password reset need it;
  without it those endpoints answer 503, while the rest of the app keeps working.

The database needs no configuration in development. `docker-compose.yml` defaults to
`DB_USERNAME=application`, `DB_PASSWORD=password` and `DB_DATABASE=application`, and computes
`DATABASE_URL` for the `python` service from those values as
`postgresql+asyncpg://…@postgres:5432/…`. Set `DB_USERNAME`, `DB_PASSWORD` or `DB_DATABASE` in
`.env` only if you want to override those defaults. Do not set `DATABASE_URL` in the local
`.env`: compose supplies it, and production is where `DATABASE_URL` is set explicitly.

Other optional development variables:

- **`DEV_FAKE_USER`** — a JSON object describing the fake Telegram user for the Telegram entry
  path outside Telegram,
  for example `DEV_FAKE_USER='{"id":123456789,"first_name":"Dev"}'`. `id` must be a positive
  integer and `first_name` a string; `username`, `photo_url` and `language_code` are optional.
  It is read only when `ENV` is exactly `development` and the variable is set; a malformed value
  logs a warning and disables the fake user. See [The front end without
  Telegram](#the-front-end-without-telegram).
- **`RUN_BOT`** — set `RUN_BOT=false` to serve the API without starting the bot's long polling.
  It defaults to `true`.
- **`MINI_APP_NAME`** — the short name BotFather's `/newapp` gave the mini app, used in links to
  a reading. It defaults to `app`.
- **`LOG_FILE`** — optional path for file logging, set to `logs/app.log` in `.env.example`.
  Every request, HTTP error detail and server traceback is written there as well as to stdout.
  Compose mounts `./logs` at `/app/logs`, so on the host the file is `logs/app.log`
  (`tail -f logs/app.log`). Request lines carry client, method, path, status and duration;
  headers, bearer tokens and request bodies are not logged unless `LOG_REQUEST` is on. Remove
  the line to log to stdout only.
- **`LOG_REQUEST`** — defaults to `false`. Set `LOG_REQUEST=true` to log the full URL (including
  query string) and raw payload (body) of every incoming request; bodies over 8 KB are truncated
  and newlines are escaped. Payloads can contain `initData` and private notes, so use it only
  while debugging locally and keep it off in production.

## What goes in Docker

Everything. Postgres and the application both, and there is nothing to install on your machine
beyond Docker itself — not Python, not `uv`, not Node or `npm`.

That is a change from how this document first described things. The original plan kept the
application outside Docker on the argument that a container costs you hot reload: every edit
means a rebuild, and a "change a line, see the result" loop that stretches from half a second to
half a minute is fatal for development. The argument was sound, but the premise was wrong. Each
development image bakes its dependencies in and bind-mounts the source: the Python image runs
uvicorn with `--reload`, and the Node image runs the Vite dev server, so an edit on your machine
is an edit inside the container and both reload on save. You get the reload loop and a single
install story at once.

The development images live separately: `../infrastructure/python.Dockerfile` (Python 3.12 + `uv`,
for the API and bot) and `../infrastructure/node.Dockerfile` (Node 24 + Vite, for the mini app).
Production uses a different, self-contained build from the root `../infrastructure/Dockerfile` — see
`docs/deployment.md`.

The compose file is three services:

- **`postgres`** — `postgres:16`, on a named volume, with a healthcheck the app waits for. Its port
  is deliberately **not** published to your machine: nothing outside the compose network needs
  it, and `make psql` reaches it from inside. Its user, password and database default in compose
  to `application` / `password` / `application`; `DB_USERNAME`, `DB_PASSWORD` and `DB_DATABASE`
  in `.env` are optional overrides.
- **`python`** — built from `../infrastructure/python.Dockerfile`, with `./server`, `./locales` and
  `./tests` bind-mounted, on port 8000. Compose computes its `DATABASE_URL` from the database
  variables and points it at `postgres:5432`, so `.env` does not need to carry one locally. It sits
  on this project's own network, where `postgres` lives, and on `application-network`, which is
  shared with other projects on the machine. `application-network` is declared `external`, so
  it has to exist before compose starts: `make network` creates it.
- **`node`** — built from `../infrastructure/node.Dockerfile`, with `./app` and `./locales`
  bind-mounted, on port 5173. The container keeps its own `node_modules` in an anonymous volume
  so the host's copy does not shadow it. Vite proxies `/api` and `/tg` to `http://python:8000`
  inside the network. It also joins the project network and `application-network`.

The Python virtualenv lives at `/opt/venv`, outside `/app`, precisely so the bind mounts cannot
shadow it.

Edits to `./server`, `./locales` and `./tests` (Python) and `./app` and `./locales` (Node) are
picked up live. Everything else is baked into the images and needs a rebuild: `alembic.ini`,
`pyproject.toml`, `uv.lock`, `app/package.json`, `app/package-lock.json` and both Dockerfiles.
Use `make restart` to rebuild and recreate the containers, or `make build` for a clean no-cache
build followed by `make start`. Changes to `.env` also need `make restart` because compose reads
it when creating containers.

## What an ordinary day looks like

There is a `Makefile`; run `make` with no target to see every command. The ones you want:

```bash
make start
```

That builds and starts all three containers: the database, the API on port 8000, and the mini
app's dev server on port 5173. Both reload when you save. Then, in its own terminal, the tunnel:

```bash
make tunnel
```

Leave it running — remember that restarting it hands you a new address, which has to go back
into BotFather. Everything else happens through short-lived commands rather than terminals you
keep open:

```bash
make logs
```

```bash
make test
```

```bash
make migrate
```

`make test ARGS="-k plural"` narrows the run to one thing while you iterate on it. `make ssh`
opens a shell in a one-off `python` container when you want to poke around; for the `node`
service, use `make ssh SERVICE=node`. `make psql` opens the database.

When something is badly wedged, `make restart` stops, rebuilds and starts the containers;
`make stop` stops and removes them but keeps the database. `make reset-db` throws the database
away and starts over, and asks you to type `yes` first because it takes your books and progress
with it. `make clean` removes the containers, the database volume and the local images as well.

The bot runs on long polling locally, inside that same `python` container, so it needs no public
URL. Set `RUN_BOT=false` in `.env` if you want the API without the bot. Only the mini app needs
a public address, which is what the tunnel is for — and the tunnel points at **5173**, the dev
server, not at 8000. Vite forwards `/api` and `/tg` from there to the API container, so one
tunnel covers both. In production there is no dev server and no proxy: the API serves the built
app itself.

When the bot connects, it registers only `/start` and `/help` for private chats and sets its
menu button to open the app. Group-chat command menus are cleared. The menu button uses the
default locale label and the same generic app URL; it is configured after Telegram accepts the
token and never blocks the API if Telegram refuses the call.

### All make targets

| Target | What it does |
|---|---|
| `make env` | copy `.env.example` to `.env` if `.env` does not exist |
| `make webhook-secret` | replace `WEBHOOK_SECRET` in `.env` with a fresh random value |
| `make jwt-secret` | replace `JWT_SECRET` in `.env` with a fresh random value |
| `make secrets` | regenerate both `WEBHOOK_SECRET` and `JWT_SECRET` in `.env` |
| `make network` | create the shared external `application-network` if it is missing |
| `make start` | build the images and start all three containers in the background |
| `make stop` | stop and remove the containers |
| `make restart` | `make stop` then `make start` |
| `make build` | rebuild the images without cache |
| `make build-cached` | rebuild the images using the cache |
| `make logs` | follow the logs of all services |
| `make ssh` | open a shell in a one-off `python` container; `make ssh SERVICE=node` opens one for the `node` service |
| `make test` | run the server tests; `ARGS` narrows the run |
| `make web-test` | run the mini app tests; `ARGS` narrows the run |
| `make web-build` | type-check and build the mini app into `app/dist` |
| `make web-install` | install the mini app's locked dependencies in the node container and restart it |
| `make migrate` | apply every pending Alembic migration |
| `make migration m="..."` | generate a migration from the models |
| `make downgrade` | roll back the last migration |
| `make psql` | open a `psql` shell on the development database |
| `make tunnel` | expose the mini app on port 5173 over HTTPS with `cloudflared` |
| `make reset-db` | DESTRUCTIVE: delete the database volume and start a fresh database |
| `make clean` | remove containers, the database volume and the local images |

### The mini app's own commands

Node is not needed on the host — the mini app has its own container, like the server:

```bash
make web-build
```

```bash
make web-test
```

`make web-test ARGS="Cover"` narrows the run. `make web-install` runs `npm ci` in the running
node container and restarts its dev server, which is the quickest way to sync dependencies
after editing `app/package.json` or `app/package-lock.json`. `make ssh SERVICE=node` opens a
shell in a one-off Node container, and `make logs` follows the logs of all services.
Dependencies live in the container's `node_modules` volume, not in the bind mount, so without
an install or rebuild the node container keeps its old dependencies.

`app/node_modules` on the host is only for your editor. The container keeps its own copy,
because packages with native parts are built for the platform they were installed on and the
host's would not run inside Linux.


## The front end without Telegram

Most of the time it is easier to look at the layout in a plain browser, without a phone in
hand. The app now has two entry paths:

- **Browser:** register or log in with email and password under `/api/auth/*`. Registration and
  password reset need the optional SMTP variables; without them those endpoints answer 503, while
  the rest of the app keeps working. The access JWT lasts seven days in browser storage, and
  `/api/auth/refresh` rotates the HttpOnly refresh cookie.
- **Telegram entry path in a plain browser:** there is no `initData`, so the server does not know
  who you are. The answer is a fake profile in development mode, enabled **only** when
  `ENV=development` **and** `.env` explicitly sets `DEV_FAKE_USER` to a JSON object describing a
  Telegram user, for example `DEV_FAKE_USER='{"id":123456789,"first_name":"Dev"}'`. `id` must be a
  positive integer and `first_name` a string; `username`, `photo_url` and `language_code` are
  optional. Both conditions, every time, checked in one place — `server/auth/dev_user.py`. A
  malformed value is refused with a warning in the log and disables the fake user; it never falls
  back to a surprise identity.

The fake user is the one place where we deliberately bypass authorization, so it needs:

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
