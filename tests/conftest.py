import pytest
from fastapi.testclient import TestClient

REQUIRED_ENV = {
    "ENV": "development",
    "BOT_TOKEN": "123:abc",
    "WEBHOOK_SECRET": "s",
    "DATABASE_URL": "postgresql+asyncpg://u@h/d",
    "PUBLIC_URL": "https://example.test",
    "JWT_SECRET": "j",
}


@pytest.fixture
def env(monkeypatch):
    for key, value in REQUIRED_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("DEV_FAKE_USER", raising=False)
    from server.config import get_settings

    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


@pytest.fixture
def client(env):
    from server.main import app

    with TestClient(app) as c:
        yield c
