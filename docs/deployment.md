# Production

What the running system looks like once it is deployed. Local development is a different shape
and is described in `docs/local-dev.md`.

## The whole thing

```
  Members' phones  ──────────────▶ ┌──────────────────────────────────────┐
  (load the app)                   │  Your host (Fly.io or Railway)       │
                                   │                                      │
  Telegram Bot API ◀─────────────▶ │  uvicorn               Postgres      │
  (updates and calls)              │   FastAPI       ◀───▶   all data     │
                                   │   aiogram webhook       covers too   │
                                   │   built mini app                     │
                                   │   APScheduler                        │
                                   └──────────────────────────────────────┘
```

Two boxes. That is the entire production estate: one container and one database. No object
storage, no auth service, no queue, no separate front-end host, no CDN of our own.

## Why one process

The bot, the HTTP API, the built mini app and the reminder scheduler all live in a single ASGI
application, served by uvicorn behind one domain.

- **One origin for the API and the front end** means no CORS to configure, and no chance of the
  mini app talking to a stale API version. Telegram loads the page from `https://<host>/` and
  the page calls `https://<host>/api/…`.
- **The bot is a route, not a service.** aiogram takes updates from any web framework, so
  `POST /tg/webhook` validates the JSON into an `Update` and calls
  `dispatcher.feed_update(bot, update)`. It needs the same database and the same code that
  renders announcements; a separate bot service would mean deploying two things that must stay
  in step.
- **Cron lives in-process** via APScheduler. At this scale — a handful of reminders per round —
  a separate scheduler would be more machinery than the job deserves.

The cost of this choice is that the process is a single point of failure: if it is down, both
the bot and the app are down. For a 30-person club that is the right trade. If the process ever
needs to scale horizontally, the cron job is the one part that must not run twice — that is the
thing to fix first, not the architecture.

## Where the mini app lives

**Source:** `app/` in this repository — React + Vite, same repo as the Python server, with its
request and response types generated from the server's OpenAPI schema.

**In production it is not a service.** The root `../infrastructure/Dockerfile` builds it in a Node stage and
copies the output into the Python runtime image, where FastAPI serves it with `StaticFiles`.
There is no separate deployment, no second domain, no CDN account.

Route order inside the app matters, because the front end gets the catch-all:

```
/api/*        the API routers
/tg/webhook   Telegram updates
/assets/*     hashed JS and CSS from the Vite build
/*            index.html  ← everything else, so client-side routes work on reload
```

The catch-all is registered last. Mount it first and it swallows the API — in FastAPI that
means the root `StaticFiles` mount comes after every `include_router`.

### Why not Vercel or a CDN

The mini app could be deployed separately as static hosting, and for most projects that would
be the obvious move. Here it is the wrong one:

- The page and the API would be on different origins, so every request needs CORS — and
  `initData` travels on those requests.
- The front end and the API would deploy independently, so a schema change could land in one
  and not the other. One container means that cannot happen.
- BotFather holds one URL for the mini app. Two origins means remembering which one it points
  at, forever.

The only real argument for splitting is global edge latency, and the club is in one country.

### Two caching rules, and they are not optional

Telegram's in-app webview caches aggressively, and a stale mini app is the single most annoying
failure mode of this kind of project — it shows up as "the app is blank for some people and
fine for others", days after a deploy.

- **Hashed asset filenames** (Vite does this by default) served with a long `Cache-Control`.
  `app-a1b2c3.js` can be cached for a year, because a new build produces a new name.
- **`index.html` must never be cached.** `Cache-Control: no-store`. It is the file that points
  at the hashed assets, and a cached copy will go on asking for files that no longer exist.

Get these two backwards and the app breaks for exactly the people who used it most recently.

### The one script that is not bundled

`https://telegram.org/js/telegram-web-app.js` must be loaded with a plain `<script>` tag in
`index.html`, not installed from npm and bundled. It is what provides `window.Telegram.WebApp`
— `initData`, `setHeaderColor`, `BackButton`, `HapticFeedback`, the lot. Bundling a copy means
running a version that may not match the client the app is running inside.

Outside Telegram that object does not exist, which is exactly why local development needs the
fake user described in `docs/local-dev.md`.

## Two ways traffic arrives

They are genuinely different paths, and confusing them is the most common source of "why does
it work locally but not in production".

**A member opens the app.** Her Telegram client loads `https://<host>/` directly over HTTPS,
like any web page. It never goes through the Bot API. The server returns the built React app;
the app then calls `POST /api/session` with `initData`, and the server validates the signature
and asks the Bot API whether this person is in the group.

**Telegram delivers an update.** When someone taps a button in the chat, Telegram POSTs to
`https://<host>/tg/webhook`. In production the bot uses a webhook rather than long polling,
because the process is already a web server and polling would waste an open request forever.

The webhook is registered once with `setWebhook`, protected by `secret_token` so that nothing
else can forge an update, and that token lives in the environment alongside the bot token.

## Environment

Everything that differs between local and production is an environment variable, never a file
in the repository:

| Variable | What it is |
|---|---|
| `BOT_TOKEN` | the production bot, from BotFather |
| `WEBHOOK_SECRET` | the `secret_token` passed to `setWebhook` |
| `DATABASE_URL` | the managed Postgres connection string (`postgresql+asyncpg://…`) |
| `PUBLIC_URL` | the host's own address, used to build `startapp` links, web invite links and email links |
| `JWT_SECRET` | signs the seven-day user JWT and hashes refresh/one-time secrets |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_START_TLS`, `SMTP_SSL` | outgoing email for verification and password reset; without them mail-sending auth endpoints answer 503 |

`DATABASE_URL` needs the async driver (`postgresql+asyncpg://…`), not the bare `postgresql://`
that most providers hand you. It is a five-minute confusion that happens to everyone once.
Production sets it explicitly. Local development does not: `docker-compose.yml` computes it for
the `python` service from the database variables and points it at the `postgres` service, with
defaults for the user, password and database name.

The production bot token should not exist on the development machine at all. See
`docs/local-dev.md` for why the two bots stay apart.

## Deploying

Push to `main` → build → run `alembic upgrade head` → start the new container → switch traffic.
Both Fly.io and Railway do this from the root `../infrastructure/Dockerfile` with no extra tooling, so the deploy
pipeline is a Dockerfile and a GitHub Action.

The root `../infrastructure/Dockerfile` is multi-stage: a Node stage that runs `vite build`, and a Python runtime
stage that installs dependencies and copies the built assets in from the Node stage. The Node
toolchain does not ship to production. The development images under `infrastructure/` are only
for local development; production builds the root `../infrastructure/Dockerfile`.

Migrations run before the new container takes traffic, and must be backwards compatible with
the version still serving: add columns, do not rename them in the same release. At this scale a
few seconds of downtime would be acceptable, but getting this habit right early costs nothing.

## Backups

The database is the only thing that cannot be rebuilt from the repository, and it holds the
club's whole history plus every cover image. Managed Postgres on a paid plan takes automated
snapshots; on a free plan it does not, so the dump is yours to arrange (see *Running it for
nothing*). Either way the thing worth doing is **restoring one once**, before the club depends
on the app. An untested backup is a rumour.

## Cost

Around $5/month: one small always-on machine and a small Postgres instance. The database grows
by a few megabytes a year, dominated by cover images at roughly 100 KB each after resizing.
Nothing here scales with traffic in a way that could surprise the bill.

## Running it for nothing

It can be free, with caveats worth reading before choosing. Figures checked December 2026;
free tiers move, so re-check before signing up.

The requirement that rules most free tiers out: **the process must be awake** when Telegram
delivers a webhook and when the scheduler fires. A tier that sleeps after fifteen idle minutes
turns the first request of the day into a minute-long cold start, which Telegram reads as a
failed webhook.

| Option | Cost | What it costs you instead |
|---|---|---|
| **Fly.io + Neon** | $0 | A card on file. Fly.io gives $5 of usage a month; a 256 MB always-on machine is about $2.19 of it. Over $5 you pay the difference. |
| **Oracle Cloud Always Free** | $0 | You become the sysadmin. Still free as of December 2026 (2 Arm OCPUs and 12 GB, halved from 4/24 in June 2026 without announcement). Oracle reclaims instances it judges idle — under ~20% CPU at the 95th percentile — and an app for thirty people is exactly that. |
| **A machine at home** | $0 | Your electricity and your uptime. A `cloudflared` named tunnel gives it a public HTTPS name with no port forwarding; the same tool the dev setup already uses. |
| **Render free** | $0 | Not viable. Sleeps after 15 idle minutes, and its free Postgres is deleted 30 days after creation. |

**Recommended free path: Fly.io for the machine, Neon for Postgres.** Nothing in the design
changes — same Dockerfile, same single process, APScheduler keeps running in it. Neon's free
compute scales to zero after 5 idle minutes and cannot be told not to, so the first query after
a quiet night pays a wake-up of a second or so. At this scale that is invisible.

**The catch nobody advertises: free tiers do not back up.** Supabase Free takes no automatic
backups at all; Neon Free keeps a 6-hour restore window, which protects you from a bad migration
and not from noticing a problem on Tuesday. Since the database is the only thing that cannot be
rebuilt from this repository, a free deployment needs its own `pg_dump` on a schedule, written
somewhere that is not the same provider. That is a job for the same APScheduler that sends the
reminders.

**Cloudflare cannot host this back end** — see design doc section 6, approach C. Serving the
mini app from Cloudflare Pages while the API lives elsewhere is possible but not worth it: it
splits one deploy into two and adds a CORS seam where there is none today.

## Choosing the host

Fly.io and Railway both fit. Fly.io is cheaper at the small end, fits inside its own monthly
credit at this size (see *Running it for nothing*), and its always-on machines suit a process
that must hold a webhook and run cron; Railway is simpler to operate and its Postgres is easier
to click through. The decision does not affect any application code — it changes deployment
configuration and a deploy workflow — so it is deliberately left to stage 0.

## How you find out something is wrong

Worth deciding at stage 0, because a silent failure here looks exactly like "nobody is using
the app":

- **The webhook stopped being delivered.** `getWebhookInfo` reports
  `last_error_date` and `last_error_message`; checking it on a schedule is the cheapest
  possible monitoring and catches an expired certificate or a crashed container.
- **Cron did not fire.** A reminder that never arrives is invisible. Log every APScheduler run,
  including the ones that found nothing to do.
- **The database is full or unreachable.** The health check should touch Postgres, not just
  return 200 from the web server.
