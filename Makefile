# Local development. Everything runs in Docker — uv and Python are not needed on the host.
# Run `make` with no target to see this list.

COMPOSE := docker compose
APP     := $(COMPOSE) exec -T app
ARGS    ?=

.DEFAULT_GOAL := help
.PHONY: help init up down restart rebuild ps logs shell test migrate migration downgrade psql tunnel reset-db clean

help:  ## Show this list
	@grep -hE '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

init:  ## Create .env from .env.example if it does not exist yet
	@test -f .env && echo ".env already exists, leaving it alone" || (cp .env.example .env && echo "Created .env — open it and fill in BOT_TOKEN and PUBLIC_URL")

up:  ## Build and start the containers
	$(COMPOSE) up -d --build

down:  ## Stop the containers, keeping the database
	$(COMPOSE) down

restart:  ## Recreate the app container — needed after editing the Dockerfile or alembic.ini
	$(COMPOSE) up -d --build --force-recreate app

rebuild:  ## Rebuild the app image from scratch, ignoring the cache
	$(COMPOSE) build --no-cache app

ps:  ## Show container status
	$(COMPOSE) ps

logs:  ## Follow the app log
	$(COMPOSE) logs -f app

shell:  ## Open a shell inside the app container
	$(COMPOSE) exec app bash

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
	$(COMPOSE) exec db psql -U bookclub -d bookclub

tunnel:  ## Expose port 8000 over HTTPS so Telegram can load the mini app
	@command -v cloudflared >/dev/null || (echo "cloudflared is not installed. Either 'brew install cloudflared' or run 'ngrok http 8000' instead." && exit 1)
	cloudflared tunnel --url http://localhost:8000

reset-db:  ## DESTRUCTIVE: delete the database volume and start over
	@echo "This deletes the local database and everything in it, including any books and progress you entered."
	@printf 'Type yes to continue: ' && read answer && [ "$$answer" = "yes" ] || (echo "Left untouched." && exit 1)
	$(COMPOSE) down -v
	$(COMPOSE) up -d db
	@echo "Fresh database. Run 'make migrate' once it is healthy."

clean:  ## Remove containers, the database volume and the built image
	$(COMPOSE) down -v --rmi local
