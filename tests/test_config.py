import pytest
from pydantic import ValidationError

from server.config import Settings


def test_settings_read_from_environment(env):
    s = Settings()
    assert s.env == "development"
    assert s.bot_token.get_secret_value() == "123:abc"
    assert s.dev_fake_user is None


def test_database_url_must_be_async_driver(env):
    env.setenv("DATABASE_URL", "postgresql://u@h/d")
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize("secret", ["", "short", "x" * 15, " " * 20, "  short  " + " " * 10, "CHANGEME"])
def test_webhook_secret_must_not_be_empty_or_short(env, secret):
    # An empty secret means Telegram sends no header at all: an open webhook.
    env.setenv("WEBHOOK_SECRET", secret)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize(
    "secret", ["", "short", "x" * 31, " " * 40, "  short  " + " " * 40, "CHANGEME"]
)
def test_jwt_secret_must_be_long_enough(env, secret):
    # It signs session tokens: a weak key is a forgeable admin.
    env.setenv("JWT_SECRET", secret)
    with pytest.raises(ValidationError):
        Settings()


def test_a_32_character_jwt_secret_is_accepted(env):
    env.setenv("JWT_SECRET", "x" * 32)
    assert Settings().jwt_secret.get_secret_value() == "x" * 32


# The values below are injected by the test itself; no real secret is ever involved.
SHORT_JWT_CANARY = "canary-jwt-too-short"  # 20 characters: rejected by its own validator
SYNC_URL_CANARY_PASSWORD = "canary-db-password-9f3a"


def test_a_rejected_jwt_secret_is_not_echoed_in_the_validation_error(env):
    # pydantic repeats the rejected input in its error, and that error reaches the boot log.
    env.setenv("JWT_SECRET", SHORT_JWT_CANARY)
    with pytest.raises(ValidationError) as caught:
        Settings()
    message = str(caught.value)
    assert "jwt_secret" in message  # still says which field failed...
    assert SHORT_JWT_CANARY not in message  # ...but not what it held


def test_a_rejected_database_url_does_not_leak_its_password(env):
    env.setenv("DATABASE_URL", f"postgresql://user:{SYNC_URL_CANARY_PASSWORD}@h/d")
    with pytest.raises(ValidationError) as caught:
        Settings()
    message = str(caught.value)
    assert "database_url" in message
    assert SYNC_URL_CANARY_PASSWORD not in message


def test_repr_and_str_of_settings_carry_no_secret(env):
    env.setenv("BOT_TOKEN", "999:canary-bot-token")
    env.setenv("WEBHOOK_SECRET", "canary-webhook-secret-0123")
    env.setenv("JWT_SECRET", "canary-jwt-secret-0123456789-0123456789")
    env.setenv("DATABASE_URL", "postgresql+asyncpg://user:canary-db-pw@h/d")
    s = Settings()
    shown = repr(s) + str(s)
    for canary in ("canary-bot-token", "canary-webhook-secret", "canary-jwt-secret", "canary-db-pw"):
        assert canary not in shown
    assert "public_url" in shown  # the repr is still a useful one


def test_the_secrets_remain_readable_where_they_are_used(env):
    s = Settings()
    assert s.webhook_secret.get_secret_value() == "test-webhook-secret-0123"
    assert s.database_url.get_secret_value() == "postgresql+asyncpg://u@h/d"
