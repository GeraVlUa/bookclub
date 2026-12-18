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
