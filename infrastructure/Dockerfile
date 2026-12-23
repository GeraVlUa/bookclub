# syntax=docker/dockerfile:1

# Production image: the API, the Telegram webhook and the mini app behind one origin.
# Contains no secrets: configuration arrives as environment variables at run time.

# ---- web: builds the mini app; only its output reaches the runtime stage ----
FROM node:24-slim AS web

# The app imports ../locales (shared with the server), so it is built one level down.
WORKDIR /build/app

COPY ../app/package.json app/package-lock.json ./
RUN npm ci

# Listed explicitly so a host-side node_modules or dist never enters the build.
COPY ../app/index.html app/tsconfig.json app/vite.config.ts ./
COPY ../app/src ./src
COPY ../locales /build/locales
RUN npm run build

# ---- runtime: the Python API and the built mini app ----
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY ../pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY ../alembic.ini ./
COPY ../server ./server
COPY ../locales ./locales
COPY --from=web /build/app/dist ./app/dist

# Run as an unprivileged user. Application code and the virtualenv stay owned by root and
# read-only to it: a compromised process cannot rewrite the code it is running. Nothing needs
# a writable path: Alembic and uvicorn only read, and bytecode is not written (see the ENV above).
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
USER app

EXPOSE 8000
# Migrate, then serve. `exec` hands PID 1 to uvicorn so it receives the stop signal.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn server.main:app --host 0.0.0.0 --port 8000"]
