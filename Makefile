# Local development. Everything runs in Docker — uv, Python and Node are not needed on the host.
# Run `make` with no target to see this list.

COMPOSE := docker compose
SERVICE ?= python
APP     := $(COMPOSE) exec -T python
NODE    := $(COMPOSE) exec -T node
NETWORK := application-network
ARGS    ?=

.DEFAULT_GOAL := help

include .env
.PHONY: help env webhook-secret jwt-secret secrets network start stop restart build build-cached logs ssh \
        test web-test web-build web-install migrate migration downgrade psql tunnel reset-db clean

help:  ## Show this list
	@grep -hE '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

# Replace KEY=... in .env with a fresh random hex value, preserving every other line.
ENV_FILE := .env
define set_secret
	@test -f $(ENV_FILE) || (echo "No $(ENV_FILE) yet — run 'make env' first." && exit 1)
	@command -v openssl >/dev/null 2>&1 || (echo "openssl is required to generate secrets." && exit 1)
	@value=$$(openssl rand -hex $(2)); \
	if grep -q '^$(1)=' $(ENV_FILE); then \
		awk -v key='$(1)' -v value="$$value" 'BEGIN { FS=OFS="=" } $$1 == key { $$2 = value } { print }' $(ENV_FILE) > $(ENV_FILE).tmp && mv $(ENV_FILE).tmp $(ENV_FILE); \
	else \
		printf '%s=%s\n' '$(1)' "$$value" >> $(ENV_FILE); \
	fi; \
	echo "Regenerated $(1) in $(ENV_FILE). Run 'make restart' to apply."
endef

# --- environment and lifecycle -------------------------------------------------

env:  ## Create .env from .env.example if it does not exist
	@if [ -f .env ]; then echo ".env already exists, leaving it alone"; else cp .env.example .env; echo "Created .env — open it and fill in BOT_TOKEN and PUBLIC_URL"; fi

webhook-secret:  ## Regenerate WEBHOOK_SECRET in .env
	$(call set_secret,WEBHOOK_SECRET,24)

jwt-secret:  ## Regenerate JWT_SECRET in .env
	$(call set_secret,JWT_SECRET,32)

secrets:  ## Regenerate WEBHOOK_SECRET and JWT_SECRET in .env
	$(call set_secret,WEBHOOK_SECRET,24)
	$(call set_secret,JWT_SECRET,32)

network:  ## Create the shared docker network if it does not exist
	@docker network inspect $(NETWORK) >/dev/null 2>&1 || docker network create $(NETWORK)

start:
	$(COMPOSE) up -d

stop:  ## Stop the containers, keeping the database
	$(COMPOSE) down

restart: stop start  ## Recreate all containers

build:  ## Build all images from scratch, ignoring the cache
	$(COMPOSE) build --no-cache

build-cached:  ## Build all images using the cache
	$(COMPOSE) build

logs:  ## Follow the logs of every service
	$(COMPOSE) logs -f

ssh:  ## Run a shell in a one-off container — make ssh SERVICE=node (default: python)
	$(COMPOSE) run --rm $(SERVICE) bash


# --- dependencies (uv, into ./.venv) -----------------------------------------

install:
	docker compose run --rm $(SERVICE) uv sync --locked

add:
	docker compose run --rm $(SERVICE) uv add $(pkg)

add-dev:
	docker compose run --rm $(SERVICE) uv add --dev $(pkg)

remove:
	docker compose run --rm $(SERVICE) uv remove $(pkg)

lock:
	docker compose run --rm $(SERVICE) uv lock

# --- tests ---------------------------------------------------------------------

test:  ## Run the server tests — make test ARGS="-k plural" to narrow them
	$(APP) uv run pytest $(ARGS)

web-test:  ## Run the mini app tests — make web-test ARGS="Cover" to narrow them
	$(NODE) npm test -- $(ARGS)

web-build:  ## Type-check and build the mini app into app/dist
	$(NODE) npm run build

web-install:  ## Install the mini app's locked dependencies and restart its dev server
	$(NODE) npm ci
	$(COMPOSE) restart node

# --- database ------------------------------------------------------------------

migrate:  ## Apply every pending migration
	$(APP) uv run alembic upgrade head

migration:  ## Generate a migration — make migration m="add wishes table"
	@test -n "$(m)" || (echo 'Give it a message: make migration m="what changed"' && exit 1)
	$(APP) uv run alembic revision --autogenerate -m "$(m)"

downgrade:  ## Roll back the last migration
	$(APP) uv run alembic downgrade -1

psql:  ## Open a psql shell on the development database
	$(COMPOSE) exec postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

reset-db:
	docker exec -i postgres psql -U $(DB_USERNAME) -d $(DB_DATABASE) -c "DROP DATABASE IF EXISTS $(DB_DATABASE);"
	docker exec -i postgres psql -U $(DB_USERNAME) -d $(DB_DATABASE) -c "CREATE DATABASE $(DB_DATABASE);"

	#$(COMPOSE) down -v
	#make restart

# --- mini app over HTTPS -------------------------------------------------------

ngrok-tunnel:  ## Expose the mini app over HTTPS so Telegram can load it
	@command -v ngrok >/dev/null || (echo "ngrok is not installed. Install it with 'brew install ngrok', then run 'ngrok config add-authtoken <token>' once." && exit 1)
	#ngrok http 5173
	ngrok http 5173 --url https://fumarolic-unfatty-lisha.ngrok-free.dev

tunnel:  ## Expose the mini app over HTTPS so Telegram can load it
	@command -v cloudflared >/dev/null || (echo "cloudflared is not installed. Either 'brew install cloudflared' or run 'ngrok http 5173' instead." && exit 1)
	cloudflared tunnel --url http://localhost:5173

clean:  ## Remove containers, the database volume and the built images
	$(COMPOSE) down -v --rmi local --remove-orphans
