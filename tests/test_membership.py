"""Admin rights and access come from Telegram, through the fake transport, never from a mock of
our own function: every test here goes through a real aiogram Bot whose session cannot open a
socket, so it proves what we actually ask Telegram and what we do with the answer."""

import httpx2
import pytest
from sqlalchemy import select
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramServerError,
)
from aiogram.methods import GetChatMember
from fastapi import Depends, FastAPI

from server.api.deps import current_member, require_admin
from server.auth.membership import has_access, is_admin
from server.db.models import Club, Member
from tests.conftest import REQUIRED_ENV, sign_init_data


@pytest.fixture
def fake_api(bot_session):
    return bot_session


async def other_club(maker):
    async with maker() as session:
        row = Club(tg_chat_id=-1002, title="Another Club", locale="en")
        session.add(row)
        await session.commit()
        return row


@pytest.mark.parametrize(
    "status,expected",
    [
        ("creator", True),
        ("administrator", True),
        ("member", False),
        ("restricted", False),
        ("left", False),
        ("kicked", False),
    ],
)
async def test_admin_status_comes_from_telegram(status, expected, club, fake_api):
    fake_api.chat_member(status)
    assert await is_admin(club, 42) is expected
    # The call really went to Telegram, for this chat and this user.
    (call,) = [c for c in fake_api.calls if isinstance(c, GetChatMember)]
    assert (call.chat_id, call.user_id) == (club.tg_chat_id, 42)


@pytest.mark.parametrize(
    "status,expected",
    [
        ("creator", True),
        ("administrator", True),
        ("member", True),
        ("restricted", True),
        ("left", False),
        ("kicked", False),
    ],
)
async def test_access_ends_when_she_leaves_the_group(status, expected, club, fake_api):
    fake_api.chat_member(status)
    assert await has_access(club, 42) is expected


async def test_a_restricted_user_who_is_no_longer_in_the_chat_has_no_access(club, fake_api):
    fake_api.chat_member("restricted", is_member=False)
    assert await has_access(club, 42) is False
    assert await is_admin(club, 42) is False


async def test_the_answer_is_cached_for_five_minutes(club, fake_api, frozen_time):
    fake_api.chat_member("administrator")
    assert await is_admin(club, 42) is True
    frozen_time.tick(299)
    assert await is_admin(club, 42) is True
    assert fake_api.get_chat_member_calls == 1


async def test_one_lookup_answers_both_questions(club, fake_api):
    fake_api.chat_member("administrator")
    await is_admin(club, 42)
    await has_access(club, 42)
    assert fake_api.get_chat_member_calls == 1


async def test_the_cache_expires(club, fake_api, frozen_time):
    fake_api.chat_member("administrator")
    await is_admin(club, 42)
    fake_api.chat_member("member")  # she was demoted in the group
    frozen_time.tick(301)
    assert await is_admin(club, 42) is False
    assert fake_api.get_chat_member_calls == 2


async def test_the_cache_does_not_hand_one_clubs_rights_to_another(club, maker, fake_api):
    second = await other_club(maker)
    fake_api.chat_member("administrator", chat_id=club.tg_chat_id, user_id=42)
    fake_api.chat_member("member", chat_id=second.tg_chat_id, user_id=42)
    assert await is_admin(club, 42) is True
    assert await is_admin(second, 42) is False
    assert fake_api.get_chat_member_calls == 2


async def test_the_cache_does_not_hand_one_users_rights_to_another(club, fake_api):
    fake_api.chat_member("administrator", chat_id=club.tg_chat_id, user_id=42)
    fake_api.chat_member("member", chat_id=club.tg_chat_id, user_id=43)
    assert await is_admin(club, 42) is True
    assert await is_admin(club, 43) is False


def _failures():
    method = GetChatMember(chat_id=-1001, user_id=42)
    return [
        TelegramBadRequest(method=method, message="Bad Request: chat not found"),
        TelegramBadRequest(method=method, message="Bad Request: user not found"),
        TelegramForbiddenError(method=method, message="Forbidden: bot was kicked from the chat"),
        TelegramNetworkError(method=method, message="connection reset"),
        TelegramServerError(method=method, message="Internal Server Error"),
        RuntimeError("something nobody planned for"),
    ]


@pytest.mark.parametrize("error", _failures(), ids=lambda e: type(e).__name__ + ":" + str(e)[:30])
async def test_a_telegram_failure_means_not_an_admin_and_no_access(error, club, fake_api):
    # Premise: the answer without the failure would have been "admin", so a False below can
    # only come from the failure handling.
    fake_api.chat_member("administrator")
    fake_api.chat_member_error = error
    assert await is_admin(club, 42) is False
    assert await has_access(club, 42) is False


async def test_a_failure_is_not_cached_so_an_outage_does_not_outlive_itself(club, fake_api):
    fake_api.chat_member("administrator")
    fake_api.chat_member_error = TelegramNetworkError(
        method=GetChatMember(chat_id=-1001, user_id=42), message="down"
    )
    assert await has_access(club, 42) is False
    fake_api.chat_member_error = None  # Telegram is back
    assert await has_access(club, 42) is True
    assert await is_admin(club, 42) is True


async def test_a_fresh_cached_answer_survives_a_later_outage(club, fake_api, frozen_time):
    # A cached good answer is still served while it is fresh, even if Telegram is down.
    fake_api.chat_member("administrator")
    assert await is_admin(club, 42) is True
    fake_api.chat_member_error = RuntimeError("down")
    assert await is_admin(club, 42) is True


# --- the dependency every admin endpoint declares ---------------------------------------------


@pytest.fixture
async def admin_api(maker, env, bot_session, tmp_path):
    from server.api.session import get_session, router
    from server.config import get_settings

    get_settings.cache_clear()
    # Not create_app(): its SPA catch-all would answer a route added afterwards. No admin
    # endpoint exists yet, so this stands in for one declaring the real dependency.
    app = FastAPI()
    app.include_router(router)

    @app.post("/api/admin/ping")
    async def ping(caller=Depends(require_admin)):
        member, _club = caller
        return {"member_id": member.id}

    async def override():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = override
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def sign_in(api, user_id: int = 42) -> dict:
    raw = sign_init_data({"id": user_id, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])
    r = await api.post("/api/session", json={"init_data": raw})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def test_an_admin_endpoint_refuses_a_plain_member(admin_api, club, fake_api):
    fake_api.chat_member("member")
    headers = await sign_in(admin_api)
    assert (await admin_api.post("/api/admin/ping", headers=headers)).status_code == 403


async def test_an_admin_endpoint_admits_an_admin(admin_api, club, fake_api):
    fake_api.chat_member("administrator")
    headers = await sign_in(admin_api)
    assert (await admin_api.post("/api/admin/ping", headers=headers)).status_code == 200


async def test_an_admin_endpoint_without_a_token_is_401(admin_api, club, fake_api):
    fake_api.chat_member("administrator")
    assert (await admin_api.post("/api/admin/ping")).status_code == 401


async def test_nothing_the_client_sends_makes_her_an_admin(admin_api, club, fake_api):
    fake_api.chat_member("member")
    headers = await sign_in(admin_api)
    headers |= {"X-Admin": "true", "X-Is-Admin": "1", "X-Role": "admin"}
    r = await admin_api.post("/api/admin/ping?is_admin=true", json={"is_admin": True}, headers=headers)
    assert r.status_code == 403


async def test_demotion_in_the_group_takes_effect_on_the_next_request_after_the_cache(
    admin_api, club, fake_api, frozen_time
):
    fake_api.chat_member("administrator")
    headers = await sign_in(admin_api)
    assert (await admin_api.post("/api/admin/ping", headers=headers)).status_code == 200
    fake_api.chat_member("member")
    frozen_time.tick(301)
    assert (await admin_api.post("/api/admin/ping", headers=headers)).status_code == 403


async def test_a_telegram_outage_is_403_never_a_500(admin_api, club, fake_api, frozen_time):
    fake_api.chat_member("administrator")
    headers = await sign_in(admin_api)
    fake_api.chat_member_error = RuntimeError("down")
    frozen_time.tick(301)  # sign_in's own lookup was cached; let it expire
    assert (await admin_api.post("/api/admin/ping", headers=headers)).status_code == 403


# --- the session endpoint reports what Telegram says ------------------------------------------


@pytest.mark.parametrize("status,expected", [("administrator", True), ("creator", True), ("member", False)])
async def test_session_reports_admin_from_telegram(status, expected, admin_api, club, fake_api):
    fake_api.chat_member(status)
    raw = sign_init_data({"id": 42, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])
    r = await admin_api.post("/api/session", json={"init_data": raw})
    assert r.json()["is_admin"] is expected


async def test_the_development_fake_user_is_not_an_admin_by_being_fake(admin_api, club, fake_api, env):
    # Telegram says this id is an ordinary member: the fake identity adds nothing to that.
    from server.config import get_settings

    env.setenv("DEV_FAKE_USER", '{"id":1,"first_name":"Dev"}')
    get_settings.cache_clear()
    fake_api.chat_member("member")
    r = await admin_api.post("/api/session", json={"init_data": ""})
    assert r.status_code == 200
    assert r.json()["member"]["first_name"] == "Dev"
    assert r.json()["is_admin"] is False
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    assert (await admin_api.post("/api/admin/ping", headers=headers)).status_code == 403


async def test_the_development_fake_user_is_an_admin_only_when_telegram_says_so(
    admin_api, club, fake_api, env
):
    from server.config import get_settings

    env.setenv("DEV_FAKE_USER", '{"id":1,"first_name":"Dev"}')
    get_settings.cache_clear()
    fake_api.chat_member("administrator", chat_id=club.tg_chat_id, user_id=1)
    r = await admin_api.post("/api/session", json={"init_data": ""})
    assert r.json()["is_admin"] is True


# --- the gates: a stranger gets no session, and a token does not outlive her membership --------


@pytest.mark.parametrize("status", ["left", "kicked"])
async def test_someone_outside_the_group_gets_no_session_and_no_row(status, admin_api, club, fake_api, maker):
    fake_api.chat_member(status)
    raw = sign_init_data({"id": 42, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])
    r = await admin_api.post("/api/session", json={"init_data": raw})
    assert r.status_code == 403
    assert "token" not in r.json()
    async with maker() as s:
        assert (await s.scalars(select(Member))).all() == []


async def test_a_telegram_outage_gives_no_session_and_no_row(admin_api, club, fake_api, maker):
    fake_api.chat_member_error = RuntimeError("down")
    raw = sign_init_data({"id": 42, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])
    assert (await admin_api.post("/api/session", json={"init_data": raw})).status_code == 403
    async with maker() as s:
        assert (await s.scalars(select(Member))).all() == []


async def test_an_issued_token_stops_working_once_she_leaves_the_group(
    admin_api, club, fake_api, frozen_time
):
    from fastapi import Depends

    app = admin_api._transport.app
    app.add_api_route("/api/_whoami", lambda mc=Depends(current_member): {})
    fake_api.chat_member("member")
    headers = await sign_in(admin_api)
    assert (await admin_api.get("/api/_whoami", headers=headers)).status_code == 200

    fake_api.chat_member("left")
    # Still inside the cache window: the old answer stands (the chosen revocation latency).
    assert (await admin_api.get("/api/_whoami", headers=headers)).status_code == 200
    frozen_time.tick(301)
    assert (await admin_api.get("/api/_whoami", headers=headers)).status_code == 403
