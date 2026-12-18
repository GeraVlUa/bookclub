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
