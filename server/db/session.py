from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from server.config import get_settings


# Built on first use, not at import: importing this module must not need settings.
@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(get_settings().database_url.get_secret_value())


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


def __getattr__(name: str):
    # `server.db.session.engine` stays available, resolved lazily.
    if name == "engine":
        return get_engine()
    raise AttributeError(name)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request."""
    async with get_sessionmaker()() as session:
        yield session
