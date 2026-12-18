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
