from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    env: Literal["development", "production"]
    bot_token: str
    webhook_secret: str
    database_url: str
    public_url: str
    jwt_secret: str
    dev_fake_user: str | None = None
    # Set RUN_BOT=false to serve the API without touching Telegram at all.
    run_bot: bool = True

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
