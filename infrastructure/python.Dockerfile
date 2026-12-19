# syntax=docker/dockerfile:1

# ---- dev: development image, source is bind-mounted and uvicorn reloads on edits ----
FROM python:3.12-slim AS dev

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

# The virtualenv lives outside /app so bind mounts never shadow it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen

COPY alembic.ini ./
COPY server ./server
COPY locales ./locales
COPY tests ./tests

EXPOSE 8000
CMD ["uv", "run", "uvicorn", "server.main:app", "--reload", "--host", "0.0.0.0", "--port", "8000"]

# ---- web: builds the mini app; only its output reaches the production image ----
FROM node:24-slim AS web

# The app imports ../locales (shared with the server), so it is built one level down.
WORKDIR /build/app

COPY app/package.json app/package-lock.json ./
RUN npm ci

# Listed explicitly so a host-side node_modules or dist never enters the build.
COPY app/index.html app/tsconfig.json app/vite.config.ts ./
COPY app/src ./src
COPY locales /build/locales
RUN npm run build

# ---- prod: the API, the Telegram webhook and the mini app behind one origin ----
# The last stage, so a plain `docker build` produces it. Contains no secrets: configuration
# arrives as environment variables at run time.
FROM python:3.12-slim AS prod

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY alembic.ini ./
COPY server ./server
COPY locales ./locales
COPY --from=web /build/app/dist ./app/dist

EXPOSE 8000
# Migrate, then serve. `exec` hands PID 1 to uvicorn so it receives the stop signal.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn server.main:app --host 0.0.0.0 --port 8000"]
