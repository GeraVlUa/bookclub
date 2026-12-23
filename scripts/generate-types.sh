#!/usr/bin/env bash
# Regenerate app/src/api/types.ts from the server's OpenAPI schema, then fail if it changed.
# The committed file and the server must never drift apart; CI runs this as a gate.
#
# The schema is dumped by importing the app inside the python container with placeholder
# settings: no server to start, no database needed, and the developer's own .env is irrelevant.
set -euo pipefail

cd "$(dirname "$0")/.."

SCHEMA="$(mktemp)"
trap 'rm -f "$SCHEMA"' EXIT

DUMP='import json; from server.main import app; print(json.dumps(app.openapi()))'

if [ "${CI:-}" = "true" ]; then
  # In CI Python runs on the runner itself.
  JWT_SECRET=placeholder-jwt-secret-0123456789-abcdef WEBHOOK_SECRET=placeholder-webhook-0123 \
    BOT_TOKEN=0:placeholder PUBLIC_URL=https://example.test DATABASE_URL=postgresql+asyncpg://u@h/d \
    ENV=development RUN_BOT=false uv run python -c "$DUMP" > "$SCHEMA"
else
  docker compose exec -T \
    -e JWT_SECRET=placeholder-jwt-secret-0123456789-abcdef \
    -e WEBHOOK_SECRET=placeholder-webhook-0123 \
    -e RUN_BOT=false \
    python uv run python -c "$DUMP" > "$SCHEMA"
fi

(cd app && npx openapi-typescript "$SCHEMA" -o src/api/types.ts)

git diff --exit-code app/src/api/types.ts
echo "app/src/api/types.ts is up to date"
