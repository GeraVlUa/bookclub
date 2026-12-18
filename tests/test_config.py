import pytest
from pydantic import ValidationError

from server.config import Settings


def test_settings_read_from_environment(env):
    s = Settings()
    assert s.env == "development"
    assert s.bot_token == "123:abc"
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
    assert Settings().jwt_secret == "x" * 32
