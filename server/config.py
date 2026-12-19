from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings

MIN_WEBHOOK_SECRET_LENGTH = 16
MIN_JWT_SECRET_LENGTH = 32


class Settings(BaseSettings):
    env: Literal["development", "production"]
    bot_token: str
    webhook_secret: str
    database_url: str
    public_url: str
    jwt_secret: str
    dev_fake_user: str | None = None
    # The short name BotFather's /newapp gave the mini app: the `<app>` in
    # https://t.me/<bot>/<app>?startapp=..., the only link that opens the app from a group.
    mini_app_name: str = "app"
    # Set RUN_BOT=false to serve the API without touching Telegram at all.
    run_bot: bool = True
    # The Vite build output. Absent in development, where Vite serves the app itself.
    static_dir: Path = Path("app/dist")

    @field_validator("webhook_secret")
    @classmethod
    def webhook_secret_is_not_trivial(cls, value: str) -> str:
        # Telegram sends the secret header only when a non-empty secret was registered, so an
        # empty or tiny value does not weaken the webhook check, it removes it.
        if len(value.strip()) < MIN_WEBHOOK_SECRET_LENGTH:
            raise ValueError(
                f"WEBHOOK_SECRET must be at least {MIN_WEBHOOK_SECRET_LENGTH} characters"
            )
        return value

    @field_validator("jwt_secret")
    @classmethod
    def jwt_secret_is_not_trivial(cls, value: str) -> str:
        # This key signs session tokens: anyone who knows or guesses it can forge a token
        # for any member, including an admin.
        if len(value.strip()) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(f"JWT_SECRET must be at least {MIN_JWT_SECRET_LENGTH} characters")
        return value

    @field_validator("database_url")
    @classmethod
    def database_url_uses_async_driver(cls, value: str) -> str:
        # A sync driver would silently block the event loop on every query.
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must start with postgresql+asyncpg://")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
