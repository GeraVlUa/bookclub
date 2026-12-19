"""POST /api/session: the door every later endpoint goes through.

These tests drive the app through an in-process async client on the test's own event loop, with
the session dependency overridden to a NullPool engine on the scratch database. The process-wide
engine in server.db.session is cached and bound to whatever DATABASE_URL was set first, so
hoping the environment reaches it would silently test the wrong database.
"""

import asyncio
import json

import httpx2
import jwt
import pytest
from fastapi import Depends
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from server.db.models import Club, Member
from tests.conftest import REQUIRED_ENV, sign_init_data

BOT_TOKEN = REQUIRED_ENV["BOT_TOKEN"]


def signed(user: dict, **kwargs) -> str:
    return sign_init_data(user, BOT_TOKEN, **kwargs)


@pytest.fixture
async def db(maker):
    async with maker() as session:
        yield session


@pytest.fixture
async def api(maker, env, bot_session, tmp_path):
    # `maker` first: the scratch database is derived from the real DATABASE_URL, which `env`
    # replaces with a placeholder.
    from server.config import get_settings
    # The name the router itself holds: test_schema re-imports server.db.session, so a fresh
    # `from server.db.session import get_session` can be a different function object.
    from server.api.session import get_session
    from server.main import create_app

    env.setenv("STATIC_DIR", str(tmp_path / "no-such-dist"))
    get_settings.cache_clear()
    app = create_app()

    async def override():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = override
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def open_app(api, raw: str):
    return await api.post("/api/session", json={"init_data": raw})


async def test_first_open_creates_the_member(api, club):
    r = await open_app(api, signed({"id": 42, "first_name": "Оля"}))
    assert r.status_code == 200
    assert r.json()["member"]["first_name"] == "Оля"
    assert r.json()["is_admin"] is False


async def test_second_open_updates_rather_than_duplicates(api, club, db):
    await open_app(api, signed({"id": 42, "first_name": "Оля", "username": "olya"}))
    await open_app(api, signed({"id": 42, "first_name": "Ольга"}))
    rows = (await db.scalars(select(Member).where(Member.tg_user_id == 42))).all()
    assert len(rows) == 1
    assert rows[0].first_name == "Ольга"
    # A profile field Telegram stopped sending is cleared, not kept stale.
    assert rows[0].username is None


async def test_last_seen_at_moves_on_every_open(api, club, db):
    raw = signed({"id": 42, "first_name": "Оля"})
    await open_app(api, raw)
    first = (await db.scalars(select(Member.last_seen_at))).one()
    await asyncio.sleep(0.01)
    await open_app(api, raw)
    db.expire_all()
    second = (await db.scalars(select(Member.last_seen_at))).one()
    assert second > first


async def test_an_invalid_signature_is_rejected(api, club, db):
    r = await open_app(api, "user=%7B%7D&hash=bad")
    assert r.status_code == 401
    assert (await db.scalars(select(Member))).all() == []


async def test_a_signature_from_another_bot_is_rejected(api, club):
    r = await open_app(api, sign_init_data({"id": 1, "first_name": "X"}, "999:other"))
    assert r.status_code == 401


async def test_the_response_carries_the_resolved_locale(api, club, db):
    raw = signed({"id": 42, "first_name": "Оля"})
    # club locale uk, member override null -> uk
    assert (await open_app(api, raw)).json()["locale"] == "uk"
    # the member's own choice wins over the club's
    await db.execute(update(Member).where(Member.tg_user_id == 42).values(locale="en"))
    await db.commit()
    assert (await open_app(api, raw)).json()["locale"] == "en"


async def test_the_response_carries_the_clubs_timezone_as_stored(api, club, db):
    raw = signed({"id": 42, "first_name": "Оля"})
    # The column default, before anyone has chosen.
    assert (await open_app(api, raw)).json()["timezone"] == "UTC"
    await db.execute(update(Club).where(Club.id == club.id).values(timezone="America/Argentina/Buenos_Aires"))
    await db.commit()
    # Shown exactly as stored: it is content, and nothing here validates or rewrites it.
    assert (await open_app(api, raw)).json()["timezone"] == "America/Argentina/Buenos_Aires"


async def test_an_open_leaves_the_members_own_locale_alone(api, club, db):
    raw = signed({"id": 42, "first_name": "Оля"})
    await open_app(api, raw)
    await db.execute(update(Member).where(Member.tg_user_id == 42).values(locale="en"))
    await db.commit()
    await open_app(api, raw)
    db.expire_all()
    assert (await db.scalars(select(Member.locale))).one() == "en"


async def test_the_token_opens_the_door_for_later_requests(api, club):
    from server.api.deps import current_member

    token = (await open_app(api, signed({"id": 42, "first_name": "Оля"}))).json()["token"]
    claims = jwt.decode(token, REQUIRED_ENV["JWT_SECRET"], algorithms=["HS256"])
    assert set(claims) >= {"member_id", "club_id", "exp"}

    # Prove the dependency itself with a throwaway route, ahead of the SPA catch-all.
    app = api._transport.app
    app.add_api_route(
        "/api/_whoami",
        lambda mc=Depends(current_member): {"tg": mc[0].tg_user_id, "club": mc[1].id},
    )
    app.router.routes.insert(0, app.router.routes.pop())
    ok = await api.get("/api/_whoami", headers={"Authorization": f"Bearer {token}"})
    assert ok.status_code == 200 and ok.json()["tg"] == 42
    assert (await api.get("/api/_whoami")).status_code == 401
    assert (
        await api.get("/api/_whoami", headers={"Authorization": "Bearer nonsense"})
    ).status_code == 401
    forged = jwt.encode({"member_id": 1, "club_id": 1}, "x" * 40, algorithm="HS256")
    assert (
        await api.get("/api/_whoami", headers={"Authorization": f"Bearer {forged}"})
    ).status_code == 401


async def test_no_club_is_a_server_state_error_not_a_crash(api):
    # Nobody has added the bot to a group yet: there is no club to join.
    r = await open_app(api, signed({"id": 42, "first_name": "Оля"}))
    assert r.status_code == 503


# The fake user: the one deliberate bypass. Only a blank initData reaches it.
FAKE = json.dumps({"id": 9, "first_name": "Dev"})


async def test_blank_init_data_without_the_gate_is_rejected(api, club):
    assert (await open_app(api, "")).status_code == 401


async def test_blank_init_data_with_the_gate_open_signs_in_the_fake_user_without_rights(
    api, club, env
):
    from server.config import get_settings

    env.setenv("DEV_FAKE_USER", FAKE)
    get_settings.cache_clear()
    r = await open_app(api, "")
    assert r.status_code == 200
    assert r.json()["member"]["first_name"] == "Dev"
    assert r.json()["is_admin"] is False


async def test_the_fake_user_does_not_rescue_a_forged_payload(api, club, env):
    from server.config import get_settings

    env.setenv("DEV_FAKE_USER", FAKE)
    get_settings.cache_clear()
    assert (await open_app(api, "user=%7B%7D&hash=bad")).status_code == 401


# Review Focus 3: two first opens arriving at once must not both insert.
async def test_concurrent_first_open_creates_exactly_one_member(api, club, db):
    raw = signed({"id": 77, "first_name": "Ніна"})
    responses = await asyncio.gather(*(open_app(api, raw) for _ in range(8)))
    assert [r.status_code for r in responses] == [200] * 8
    rows = (await db.scalars(select(Member).where(Member.tg_user_id == 77))).all()
    assert len(rows) == 1
    assert len({r.json()["member"]["id"] for r in responses}) == 1


async def test_an_oversized_body_is_rejected_before_any_validation(api, club, monkeypatch):
    from server.api import session as session_module

    def boom(*args, **kwargs):
        raise AssertionError("parse_init_data must not run for an oversized body")

    monkeypatch.setattr(session_module, "parse_init_data", boom)
    r = await open_app(api, "a=" + "b" * 5000)
    assert r.status_code == 422


async def test_a_valid_token_for_a_member_who_no_longer_exists_is_rejected(api, club, db):
    from fastapi import Depends

    from server.api.deps import current_member

    token = (await open_app(api, signed({"id": 42, "first_name": "Оля"}))).json()["token"]
    await db.execute(delete(Member).where(Member.tg_user_id == 42))
    await db.commit()

    app = api._transport.app
    app.add_api_route("/api/_whoami", lambda mc=Depends(current_member): {})
    app.router.routes.insert(0, app.router.routes.pop())
    r = await api.get("/api/_whoami", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
