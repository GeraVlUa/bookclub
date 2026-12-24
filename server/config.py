from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_WEBHOOK_SECRET_LENGTH = 16
MIN_JWT_SECRET_LENGTH = 32


class Settings(BaseSettings):
    # A failed validation is printed to the boot log, and pydantic repeats the rejected input in
    # it: a too-short JWT_SECRET or a DATABASE_URL with the wrong driver (password included) would
    # be written out verbatim. This keeps the value out of the error; the field name stays.
    model_config = SettingsConfigDict(hide_input_in_errors=True)

    env: Literal["development", "production"]
    # SecretStr keeps these out of repr() and str(), so logging the settings object leaks nothing.
    # Read the value with .get_secret_value(), at the point of use only.
    bot_token: SecretStr
    webhook_secret: SecretStr
    database_url: SecretStr
    public_url: str
    jwt_secret: SecretStr
    dev_fake_user: str | None = None
    # The short name BotFather's /newapp gave the mini app: the `<app>` in
    # https://t.me/<bot>/<app>?startapp=..., the only link that opens the app from a group.
    mini_app_name: str = "app"
    # Set RUN_BOT=false to serve the API without touching Telegram at all.
    run_bot: bool = True
    # The Vite build output. Absent in development, where Vite serves the app itself.
    static_dir: Path = Path("app/dist")
    # Optional: mirror requests and server errors into this file as well as stdout.
    # Compose mounts ./logs into /app/logs, so the default `logs/app.log` lands on the host.
    log_file: Path | None = None
    # Outgoing email for verification and password reset. Optional so the app boots without
    # it; auth endpoints that must send a mail answer 503 until it is configured.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_start_tls: bool = True
    smtp_ssl: bool = False
    # LOG_REQUEST=true logs the full URL and raw payload of every incoming request. Useful for
    # local debugging, but payloads can contain initData and private notes: keep it off in
    # production and turn it on only while debugging.
    log_request: bool = False

    @field_validator("webhook_secret")
    @classmethod
    def webhook_secret_is_not_trivial(cls, value: SecretStr) -> SecretStr:
        # Telegram sends the secret header only when a non-empty secret was registered, so an
        # empty or tiny value does not weaken the webhook check, it removes it.
        if len(value.get_secret_value().strip()) < MIN_WEBHOOK_SECRET_LENGTH:
            raise ValueError(
                f"WEBHOOK_SECRET must be at least {MIN_WEBHOOK_SECRET_LENGTH} characters"
            )
        return value

    @field_validator("jwt_secret")
    @classmethod
    def jwt_secret_is_not_trivial(cls, value: SecretStr) -> SecretStr:
        # This key signs access tokens and hashes refresh/one-time secrets: anyone who knows or
        # guesses it can forge a token for any user, including a club owner.
        if len(value.get_secret_value().strip()) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(f"JWT_SECRET must be at least {MIN_JWT_SECRET_LENGTH} characters")
        return value

    @field_validator("database_url")
    @classmethod
    def database_url_uses_async_driver(cls, value: SecretStr) -> SecretStr:
        # A sync driver would silently block the event loop on every query.
        if not value.get_secret_value().startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must start with postgresql+asyncpg://")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
