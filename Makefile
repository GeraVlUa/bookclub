# Local development. Everything runs in Docker — uv and Python are not needed on the host.
# Run `make` with no target to see this list.

COMPOSE := docker compose
SERVICE := python
WEB     := web
NETWORK := application-network
APP     := $(COMPOSE) exec -T $(SERVICE)
NODE    := $(COMPOSE) exec -T $(WEB)
ARGS    ?=

.DEFAULT_GOAL := help

.PHONY: help init network up down restart rebuild ps logs shell test migrate migration downgrade psql tunnel reset-db clean \
        web-dev web-build web-test web-shell web-logs web-install web-rebuild

help:  ## Show this list
	@grep -hE '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

init:  ## Create .env from .env.example if it does not exist yet
	@test -f .env && echo ".env already exists, leaving it alone" || (cp .env.example .env && echo "Created .env — open it and fill in BOT_TOKEN and PUBLIC_URL")

network:  ## Create the shared docker network if it does not exist yet
	@docker network inspect $(NETWORK) >/dev/null 2>&1 || docker network create $(NETWORK)

up: network  ## Build and start the containers
	$(COMPOSE) up -d --build

down:  ## Stop the containers, keeping the database
	$(COMPOSE) down

restart: network  ## Recreate the app container — needed after editing the Dockerfile or alembic.ini
	$(COMPOSE) up -d --build --force-recreate $(SERVICE)

rebuild:  ## Rebuild the app image from scratch, ignoring the cache
	$(COMPOSE) build --no-cache $(SERVICE)

ps:  ## Show container status
	$(COMPOSE) ps

logs:  ## Follow the app log
	$(COMPOSE) logs -f $(SERVICE)

shell:  ## Open a shell inside the app container
	$(COMPOSE) exec $(SERVICE) bash

test:  ## Run the test suite — make test ARGS="-k plural" to narrow it
	$(APP) uv run pytest $(ARGS)

migrate:  ## Apply every pending migration
	$(APP) uv run alembic upgrade head

migration:  ## Generate a migration — make migration m="add wishes table"
	@test -n "$(m)" || (echo 'Give it a message: make migration m="what changed"' && exit 1)
	$(APP) uv run alembic revision --autogenerate -m "$(m)"

downgrade:  ## Roll back the last migration
	$(APP) uv run alembic downgrade -1

psql:  ## Open a psql shell on the development database
	$(COMPOSE) exec db sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

tunnel:  ## Expose the mini app over HTTPS so Telegram can load it
	@command -v cloudflared >/dev/null || (echo "cloudflared is not installed. Either 'brew install cloudflared' or run 'ngrok http 5173' instead." && exit 1)
	cloudflared tunnel --url http://localhost:5173

# ---- the mini app, all of it inside the container; node is not needed on the host ----

web-dev: network  ## Start the mini app's dev server on http://localhost:5173
	$(COMPOSE) up -d --build $(WEB)
	@echo "Mini app on http://localhost:5173 — it proxies /api to the API container."

web-build:  ## Type-check and build the mini app into app/dist
	$(NODE) npm run build

web-test:  ## Run the mini app's tests — make web-test ARGS="Cover" to narrow them
	$(NODE) npm test -- $(ARGS)

web-shell:  ## Open a shell inside the mini app container
	$(COMPOSE) exec $(WEB) bash

web-logs:  ## Follow the mini app log
	$(COMPOSE) logs -f $(WEB)

web-install:  ## Reinstall node dependencies after editing package.json
	$(COMPOSE) build --no-cache $(WEB)
	$(COMPOSE) up -d --force-recreate $(WEB)

web-rebuild:  ## Recreate the mini app container
	$(COMPOSE) up -d --build --force-recreate $(WEB)

reset-db: network  ## DESTRUCTIVE: delete the database volume and start over
	@echo "This deletes the local database and everything in it, including any books and progress you entered."
	@printf 'Type yes to continue: ' && read answer && [ "$$answer" = "yes" ] || (echo "Left untouched." && exit 1)
	$(COMPOSE) down -v
	$(COMPOSE) up -d db
	@echo "Fresh database. Run 'make migrate' once it is healthy."

clean:  ## Remove containers, the database volume and the built image
	$(COMPOSE) down -v --rmi local
