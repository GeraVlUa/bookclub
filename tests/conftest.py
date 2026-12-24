import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from server.db.models import Book, Club, ClubMember, ExternalProvider, User, Participation, Progress, Reading

WEBHOOK_SECRET = "test-webhook-secret-0123"

REQUIRED_ENV = {
    "ENV": "development",
    "BOT_TOKEN": "123:abc",
    "WEBHOOK_SECRET": WEBHOOK_SECRET,
    "DATABASE_URL": "postgresql+asyncpg://u@h/d",
    "PUBLIC_URL": "https://example.test",
    "JWT_SECRET": "test-jwt-secret-0123456789-0123456789",
    # Tests must never start polling or register a webhook with the real Telegram.
    "RUN_BOT": "false",
    # Never inherit the developer's local debugging switch: reading the full body up front
    # would break the streaming size-limit test (and log every test payload).
    "LOG_REQUEST": "false",
}


@pytest.fixture
def env(monkeypatch):
    for key, value in REQUIRED_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("DEV_FAKE_USER", raising=False)
    from server.config import get_settings

    from server.auth import membership
    from server.bot import bot as bot_module

    get_settings.cache_clear()
    bot_module.get_bot.cache_clear()
    # The admin-rights cache is process-wide: an answer cached by one test must never be read by
    # the next.
    membership.clear_cache()
    yield monkeypatch
    # Undo patches first (a test may replace get_bot), then drop anything built from them.
    monkeypatch.undo()
    get_settings.cache_clear()
    bot_module.get_bot.cache_clear()
    membership.clear_cache()


@pytest.fixture
def bot_session(env):
    """The one Bot the app sees in tests: backed by a fake session, never the network."""
    from server.bot import bot as bot_module
    from tests.fake_telegram import FakeSession, make_bot

    session = FakeSession()
    bot = make_bot(session)
    env.setattr(bot_module, "get_bot", lambda: bot)
    return session


class FrozenTime:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def tick(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def frozen_time(env):
    """The membership cache's clock, under the test's control."""
    from server.auth import membership

    clock = FrozenTime()
    env.setattr(membership, "_clock", clock)
    return clock


@pytest.fixture
def client(env, bot_session, tmp_path):
    """The app with no front end build: the normal development state, whatever the host has."""
    from server.config import get_settings
    from server.main import app

    env.setenv("STATIC_DIR", str(tmp_path / "no-such-dist"))
    get_settings.cache_clear()

    with TestClient(app) as c:
        yield c


@pytest.fixture
def client_with_fake_dist(env, bot_session, tmp_path):
    """The app with a stand-in for the Vite build mounted: the real one is absent under pytest."""
    from server.config import get_settings

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text('<!doctype html><div id="root"></div>')
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log('hi')")
    env.setenv("STATIC_DIR", str(tmp_path))
    get_settings.cache_clear()

    from server.main import create_app

    with TestClient(create_app()) as c:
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
        env={
            **os.environ,
            # Migrations need only the database, but Settings validates every field; do not
            # let the developer's own (possibly weak or stale) secrets decide whether tests run.
            "JWT_SECRET": REQUIRED_ENV["JWT_SECRET"],
            "WEBHOOK_SECRET": REQUIRED_ENV["WEBHOOK_SECRET"],
            "DATABASE_URL": test_url.render_as_string(hide_password=False),
        },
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


NOW = object()


def sign_init_data(user, bot_token: str, auth_date=NOW, **extra: str) -> str:
    """A signed initData query string, built the way the Telegram documentation describes.

    `user` is a dict (JSON-encoded), a str (used verbatim) or None (field omitted).
    `auth_date` defaults to now; pass an int or str, or None to omit the field.
    """
    import hashlib
    import hmac
    import json
    import time
    from urllib.parse import urlencode

    fields = dict(extra)
    if auth_date is NOW:
        auth_date = int(time.time())
    if auth_date is not None:
        fields["auth_date"] = str(auth_date)
    if user is not None:
        fields["user"] = (
            user if isinstance(user, str) else json.dumps(user, separators=(",", ":"), ensure_ascii=False)
        )
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


@pytest.fixture
async def maker(migrated_db):
    engine = create_async_engine(migrated_db.engine.url, poolclass=NullPool)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def club(maker):
    """The one club every API test works with: linked to chat -1001, ua, with an invite code."""
    async with maker() as session:
        owner = User(first_name="Owner")
        session.add(owner)
        await session.flush()
        session.add(
            ExternalProvider(
                user_id=owner.id, provider="telegram", ext_id="1"
            )
        )
        row = Club(
            tg_chat_id=-1001,
            title="Test Club",
            locale="ua",
            owner_id=owner.id,
            invite_code="test-invite-code",
        )
        session.add(row)
        await session.flush()
        session.add(ClubMember(club_id=row.id, user_id=owner.id, role="owner"))
        await session.commit()
        return row


# --- helpers shared by the API tests (plain functions, not fixtures) -----------------------------

ME, OLYA = 43, 101


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def club_headers(token: str, club_id: int) -> dict:
    """The headers every club-scoped call needs: a user JWT and the club it points at."""
    return {"Authorization": f"Bearer {token}", "X-Club-Id": str(club_id)}


async def make_club_user(
    maker, club_id: int, tg_user_id: int, first_name: str = "Ann", role: str = "member"
) -> User:
    """A user who belongs to `club_id`, created straight in the database.

    This writes the same rows the endpoints write: a global user, her Telegram provider and
    the club membership that gives her access. Idempotent: a user whose Telegram identity
    already exists (the session open may have created her) keeps her account, and an existing
    membership keeps its role — the same way `upsert_club_member` behaves.
    """
    async with maker() as session:
        user = await _telegram_user(session, tg_user_id)
        if user is None:
            user = User(first_name=first_name)
            session.add(user)
            await session.flush()
            session.add(
                ExternalProvider(
                    user_id=user.id, provider="telegram", ext_id=str(tg_user_id)
                )
            )
        if await session.get(ClubMember, (club_id, user.id)) is None:
            session.add(ClubMember(club_id=club_id, user_id=user.id, role=role))
        await session.commit()
        return user


async def _telegram_user(session, tg_user_id: int) -> User | None:
    return await session.scalar(
        select(User)
        .join(ExternalProvider, ExternalProvider.user_id == User.id)
        .where(
            ExternalProvider.provider == "telegram",
            ExternalProvider.ext_id == str(tg_user_id),
        )
    )


async def make_user(maker, tg_user_id: int, first_name: str = "Ann") -> User:
    """A global user with a Telegram identity, no club membership."""
    async with maker() as session:
        user = await _telegram_user(session, tg_user_id)
        if user is None:
            user = User(first_name=first_name)
            session.add(user)
            await session.flush()
            session.add(
                ExternalProvider(
                    user_id=user.id, provider="telegram", ext_id=str(tg_user_id)
                )
            )
            await session.commit()
        return user


async def make_club_owner(maker, club: Club, tg_user_id: int, first_name: str = "Ann") -> User:
    """A user who owns `club`: her membership role and `clubs.owner_id` both say owner, and the
    previous owner steps down to moderator — the same rows the ownership-transfer endpoint
    writes."""
    user = await make_user(maker, tg_user_id, first_name)
    async with maker() as session:
        club_row = await session.get(Club, club.id)
        previous = await session.get(ClubMember, (club.id, club_row.owner_id))
        if previous is not None and previous.user_id != user.id:
            previous.role = "moderator"
        member = await session.get(ClubMember, (club.id, user.id))
        if member is None:
            session.add(ClubMember(club_id=club.id, user_id=user.id, role="owner"))
        else:
            member.role = "owner"
        club_row.owner_id = user.id
        await session.commit()
    return user


async def user_by_tg(maker, tg_user_id: int) -> User | None:
    """The global user whose Telegram identity is `tg_user_id`, or None."""
    async with maker() as session:
        return await _telegram_user(session, tg_user_id)


async def make_installation(maker, tg_chat_id: int, title: str = "A Group") -> object:
    """A chat the bot is (not) installed in, for the linking endpoints' tests."""
    from server.db.models import ChatInstallation

    async with maker() as session:
        row = ChatInstallation(tg_chat_id=tg_chat_id, title=title)
        session.add(row)
        await session.commit()
        return row


async def sign_in(
    api, user_id: int, name: str = "Ann", club: Club | None = None, maker=None
) -> dict:
    """Headers with a user JWT and `X-Club-Id` for `user_id`.

    With `club` (and `maker`): she becomes a member of that club. Without: she creates a fresh
    club through the API. In both cases the returned headers carry the club id every club-scoped
    endpoint now requires.
    """
    raw = sign_init_data({"id": user_id, "first_name": name}, REQUIRED_ENV["BOT_TOKEN"])
    opened = await api.post("/api/session", json={"init_data": raw})
    assert opened.status_code == 200, opened.text
    token = opened.json()["token"]
    if club is not None:
        await make_club_user(maker, club.id, user_id, name)
        club_id = club.id
    else:
        r = await api.post(
            "/api/clubs",
            json={"title": "Test Club", "locale": "en", "timezone": "UTC"},
            headers=bearer(token),
        )
        assert r.status_code == 201, r.text
        club_id = r.json()["club"]["id"]
    return {"Authorization": f"Bearer {token}", "X-Club-Id": str(club_id)}


async def make_book(maker, club_id: int, pages: int | None = 432, title="Твоя вина") -> Book:
    async with maker() as session:
        row = Book(club_id=club_id, title=title, author="М. Р.", pages=pages)
        session.add(row)
        await session.commit()
        return row


async def make_reading(maker, club_id: int, book_id: int, status="active") -> Reading:
    async with maker() as session:
        row = Reading(
            club_id=club_id, book_id=book_id, status=status,
            starts_on=date(2027, 1, 6), ends_on=date(2027, 2, 3),
        )
        session.add(row)
        await session.commit()
        return row


async def my_member_id(maker, tg_user_id: int = ME) -> int:
    async with maker() as session:
        user = await _telegram_user(session, tg_user_id)
        return user.id if user is not None else None


async def join(maker, club_id: int, reading_id: int, user_id: int) -> Participation:
    async with maker() as session:
        row = Participation(club_id=club_id, reading_id=reading_id, user_id=user_id)
        session.add(row)
        await session.commit()
        return row


async def rows(maker) -> list[Progress]:
    async with maker() as session:
        return list((await session.scalars(select(Progress).order_by(Progress.id))).all())
