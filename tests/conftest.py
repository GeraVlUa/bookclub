import os
import subprocess
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

REQUIRED_ENV = {
    "ENV": "development",
    "BOT_TOKEN": "123:abc",
    "WEBHOOK_SECRET": "s",
    "DATABASE_URL": "postgresql+asyncpg://u@h/d",
    "PUBLIC_URL": "https://example.test",
    "JWT_SECRET": "j",
    # Tests must never start polling or register a webhook with the real Telegram.
    "RUN_BOT": "false",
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


ROOT = Path(__file__).resolve().parent.parent
TEST_DB = "bookclub_test"


class MigratedDb:
    def __init__(self, engine):
        self.engine = engine

    async def table_names(self) -> list[str]:
        async with self.engine.connect() as conn:
            return await conn.run_sync(lambda c: sa.inspect(c).get_table_names())


@pytest.fixture
async def migrated_db():
    """A scratch database, migrated to head, dropped afterwards.

    Derived from the real DATABASE_URL but with its own name, so the development
    data in the main database is never touched.
    """
    dev_url = make_url(os.environ["DATABASE_URL"])
    admin = create_async_engine(dev_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)'))
        await conn.execute(sa.text(f'CREATE DATABASE "{TEST_DB}"'))

    test_url = dev_url.set(database=TEST_DB)
    # Alembic's env.py reads the URL from settings, so run it as a subprocess
    # (it starts its own event loop) with the scratch URL in the environment.
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env={**os.environ, "DATABASE_URL": test_url.render_as_string(hide_password=False)},
        check=True,
    )
    engine = create_async_engine(test_url)
    try:
        yield MigratedDb(engine)
    finally:
        await engine.dispose()
        async with admin.connect() as conn:
            await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)'))
        await admin.dispose()
