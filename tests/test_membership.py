"""Access and rights: the membership row opens the app, `club_members.role` and `clubs.owner_id`
decide what the caller may do, and Telegram answers exactly one question — whether the caller's
linked Telegram account administers the group a club wants to link.

Every Telegram answer here goes through the fake transport, never a mock of our own function:
each test drives a real aiogram Bot whose session cannot open a socket, so it proves what we
actually ask Telegram and what we do with the answer.
"""

import time

import httpx2
import jwt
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

from server.api.deps import current_user, require_permission
from server.auth.membership import Standing, is_admin, standing
from server.auth.permissions import (
    ALL_PERMISSIONS,
    MEMBERS_MANAGE,
    MODERATOR_PERMISSIONS,
    permissions_for,
)
from server.auth.tokens import issue_token
from server.db.models import Club, ClubMember, ExternalProvider, User
from tests.conftest import (
    REQUIRED_ENV,
    club_headers,
    make_club_owner,
    make_club_user,
    make_user,
    sign_init_data,
)


@pytest.fixture
def fake_api(bot_session):
    return bot_session


async def other_club(maker, tg_chat_id: int = -1002):
    async with maker() as session:
        user = User(first_name="Other Owner")
        session.add(user)
        await session.flush()
        row = Club(
            tg_chat_id=tg_chat_id, title="Another Club", locale="en", owner_id=user.id
        )
        session.add(row)
        await session.flush()
        session.add(ClubMember(club_id=row.id, user_id=user.id, role="owner"))
        await session.commit()
        return row


@pytest.fixture
async def unlinked_club(maker):
    async with maker() as session:
        user = User(first_name="Owner")
        session.add(user)
        await session.flush()
        row = Club(
            tg_chat_id=None, title="Unlinked Club", locale="en",
            invite_code="unlinked-code", owner_id=user.id,
        )
        session.add(row)
        await session.flush()
        session.add(ClubMember(club_id=row.id, user_id=user.id, role="owner"))
        await session.commit()
        return row


# --- Telegram's answer: one narrow question, only for linking a group ---------------------------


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
async def test_admin_of_a_chat_comes_from_telegram(status, expected, club, fake_api):
    fake_api.chat_member(status)
    assert await is_admin(club, 42) is expected
    # The call really went to Telegram, for this chat and this user.
    (call,) = [c for c in fake_api.calls if isinstance(c, GetChatMember)]
    assert (call.chat_id, call.user_id) == (club.tg_chat_id, 42)


@pytest.mark.parametrize(
    "status,is_member,expected",
    [
        ("creator", True, Standing.ADMIN),
        ("administrator", True, Standing.ADMIN),
        ("member", True, Standing.MEMBER),
        ("restricted", True, Standing.MEMBER),
        ("restricted", False, Standing.NONE),
        ("left", True, Standing.NONE),
        ("kicked", True, Standing.NONE),
    ],
)
async def test_standing_reports_the_group_membership(status, is_member, expected, club, fake_api):
    fake_api.chat_member(status, is_member=is_member)
    assert await standing(club, 42) is expected


async def test_a_restricted_user_who_is_no_longer_in_the_chat_is_outside(club, fake_api):
    fake_api.chat_member("restricted", is_member=False)
    assert await standing(club, 42) is Standing.NONE
    assert await is_admin(club, 42) is False


async def test_the_answer_is_cached_for_five_minutes(club, fake_api, frozen_time):
    fake_api.chat_member("administrator")
    assert await is_admin(club, 42) is True
    frozen_time.tick(299)
    assert await is_admin(club, 42) is True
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
async def test_a_telegram_failure_means_not_an_admin(error, club, fake_api):
    # Premise: the answer without the failure would have been "admin", so a False below can
    # only come from the failure handling.
    fake_api.chat_member("administrator")
    fake_api.chat_member_error = error
    assert await is_admin(club, 42) is False


async def test_a_failure_is_not_cached_so_an_outage_does_not_outlive_itself(club, fake_api):
    fake_api.chat_member("administrator")
    fake_api.chat_member_error = TelegramNetworkError(
        method=GetChatMember(chat_id=-1001, user_id=42), message="down"
    )
    assert await is_admin(club, 42) is False
    fake_api.chat_member_error = None  # Telegram is back
    assert await is_admin(club, 42) is True


async def test_a_fresh_cached_answer_survives_a_later_outage(club, fake_api, frozen_time):
    # A cached good answer is still served while it is fresh, even if Telegram is down.
    fake_api.chat_member("administrator")
    assert await is_admin(club, 42) is True
    fake_api.chat_member_error = RuntimeError("down")
    assert await is_admin(club, 42) is True


# --- the stand-in app: real session routes plus routes behind the real permission dependency ----


def _make_permission_route(permission: str):
    async def route(caller=Depends(require_permission(permission))):
        return {"role": caller.role, "permissions": caller.permissions}

    return route


@pytest.fixture
async def rights_api(maker, env, bot_session, tmp_path):
    from server.api.session import get_session, router as session_router
    from server.config import get_settings

    get_settings.cache_clear()
    # Not create_app(): its SPA catch-all would answer routes added afterwards. These stand in
    # for the real admin endpoints, declaring the real dependency for every permission.
    app = FastAPI()
    app.include_router(session_router, prefix="/api")

    for permission in ALL_PERMISSIONS:
        app.add_api_route(
            f"/api/perm/{permission}", _make_permission_route(permission), methods=["POST"]
        )

    @app.get("/api/_whoami")
    async def whoami(caller=Depends(current_user)):
        return {
            "user_id": caller.user.id,
            "club_id": caller.club.id,
            "role": caller.role,
            "permissions": caller.permissions,
        }

    async def override():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = override
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def sign_in(
    api, club, maker, user_id: int = 42, name: str = "Ann", role: str = "member"
) -> dict:
    """A member of `club` with her role, signed in through the real session open."""
    await make_club_user(maker, club.id, user_id, name, role=role)
    raw = sign_init_data({"id": user_id, "first_name": name}, REQUIRED_ENV["BOT_TOKEN"])
    opened = await api.post("/api/session", json={"init_data": raw})
    assert opened.status_code == 200, opened.text
    return club_headers(opened.json()["token"], club.id)


# --- the token: user-only claims, club chosen per request ---------------------------------------


async def test_the_access_token_carries_no_club_id(rights_api, club, maker):
    opened = await rights_api.post(
        "/api/session",
        json={"init_data": sign_init_data({"id": 42, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])},
    )
    assert opened.status_code == 200
    token = opened.json()["token"]
    from server.config import get_settings

    claims = jwt.decode(
        token, get_settings().jwt_secret.get_secret_value(), algorithms=["HS256"]
    )
    # Exactly the user id and the two standard times: no club, no role, nothing else.
    assert set(claims) == {"user_id", "iat", "exp"}
    assert claims["user_id"] == opened.json()["user"]["id"]
    # No club is baked into the token: the same one opens any club she belongs to.
    await make_club_user(maker, club.id, 42, "Ann")
    second = await other_club(maker, tg_chat_id=-1003)
    await make_club_user(maker, second.id, 42, "Ann")
    for club_id in (club.id, second.id):
        r = await rights_api.get("/api/_whoami", headers=club_headers(token, club_id))
        assert r.status_code == 200, r.text
        assert r.json()["club_id"] == club_id
        assert r.json()["user_id"] == claims["user_id"]


async def test_the_token_expires(rights_api, club, maker):
    from server.config import get_settings

    settings = get_settings()
    stale = issue_token(settings, 1, now=int(time.time()) - 8 * 24 * 60 * 60)
    r = await rights_api.get("/api/_whoami", headers=club_headers(stale, club.id))
    assert r.status_code == 401


async def test_a_token_signed_with_another_key_is_refused(rights_api, club, maker):
    foreign = jwt.encode(
        {"user_id": 1, "iat": int(time.time()), "exp": int(time.time()) + 3600},
        "not-the-real-jwt-secret-0123456789",
        algorithm="HS256",
    )
    r = await rights_api.get("/api/_whoami", headers=club_headers(foreign, club.id))
    assert r.status_code == 401


async def test_missing_x_club_id_is_400_not_401(rights_api, club, maker):
    headers = await sign_in(rights_api, club, maker)
    bearer_only = {"Authorization": headers["Authorization"]}
    r = await rights_api.get("/api/_whoami", headers=bearer_only)
    assert r.status_code == 400
    assert "X-Club-Id" in r.json()["detail"]


async def test_without_a_token_nothing_is_possible(rights_api, club, maker):
    assert (await rights_api.get("/api/_whoami", headers={"X-Club-Id": str(club.id)})).status_code == 401
    assert (
        await rights_api.post(f"/api/perm/{MEMBERS_MANAGE}")).status_code == 401


async def test_a_non_member_is_403_and_says_so(rights_api, club, maker):
    """A valid token for someone who simply is not in the club: refused, not confused with
    a missing or broken token."""
    opened = await rights_api.post(
        "/api/session",
        json={"init_data": sign_init_data({"id": 900, "first_name": "Stranger"}, REQUIRED_ENV["BOT_TOKEN"])},
    )
    headers = club_headers(opened.json()["token"], club.id)
    r = await rights_api.get("/api/_whoami", headers=headers)
    assert r.status_code == 403
    assert "not a member" in r.json()["detail"]


async def test_an_unknown_club_is_403_like_any_other(rights_api, club, maker):
    headers = await sign_in(rights_api, club, maker)
    token = headers["Authorization"].removeprefix("Bearer ")
    r = await rights_api.get("/api/_whoami", headers=club_headers(token, 999999))
    assert r.status_code == 403


async def test_nothing_the_client_sends_makes_her_a_member_or_an_admin(rights_api, club, maker):
    headers = await sign_in(rights_api, club, maker)
    headers |= {"X-Admin": "true", "X-Is-Admin": "1", "X-Role": "owner", "X-Club-Role": "owner"}
    r = await rights_api.post(
        f"/api/perm/{MEMBERS_MANAGE}?is_admin=true&role=owner",
        json={"is_admin": True, "role": "owner"},
        headers=headers,
    )
    assert r.status_code == 403


async def test_removing_the_membership_ends_access_on_the_next_request(
    rights_api, club, maker
):
    headers = await sign_in(rights_api, club, maker)
    assert (await rights_api.get("/api/_whoami", headers=headers)).status_code == 200
    async with maker() as session:
        user = await session.scalar(
            select(User)
            .join(ExternalProvider, ExternalProvider.user_id == User.id)
            .where(
                ExternalProvider.provider == "telegram",
                ExternalProvider.ext_id == "42",
            )
        )
        await session.delete(await session.get(ClubMember, (club.id, user.id)))
        await session.commit()
    # No cache involved: the membership row is checked on every request.
    assert (await rights_api.get("/api/_whoami", headers=headers)).status_code == 403


# --- what each role may do ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "role,expected",
    [
        ("owner", set(ALL_PERMISSIONS)),
        ("moderator", set(MODERATOR_PERMISSIONS)),
        ("member", set()),
    ],
)
async def test_every_route_of_a_permission_answers_the_role_matrix(
    rights_api, club, maker, role, expected
):
    headers = await sign_in(rights_api, club, maker, role=role)
    for permission in ALL_PERMISSIONS:
        r = await rights_api.post(f"/api/perm/{permission}", headers=headers)
        if permission in expected:
            assert r.status_code == 200, (role, permission, r.text)
            assert r.json()["role"] == role
        else:
            assert r.status_code == 403, (role, permission)


async def test_the_role_comes_from_the_membership_row(rights_api, club, maker):
    headers = await sign_in(rights_api, club, maker, role="moderator")
    r = await rights_api.get("/api/_whoami", headers=headers)
    assert r.json()["role"] == "moderator"
    assert set(r.json()["permissions"]) == set(MODERATOR_PERMISSIONS)


async def test_clubs_owner_id_is_the_source_of_truth_for_ownership(rights_api, club, maker):
    """A membership row that still says `member` does not keep the real owner out: the club's
    own owner pointer decides, exactly as `Caller.role` documents."""
    user = await make_club_user(maker, club.id, 42, "Ann", role="member")
    async with maker() as session:
        row = await session.get(Club, club.id)
        row.owner_id = user.id  # the pointer moved; her membership row lagged behind
        await session.commit()
    raw = sign_init_data({"id": 42, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])
    opened = await rights_api.post("/api/session", json={"init_data": raw})
    headers = club_headers(opened.json()["token"], club.id)
    r = await rights_api.get("/api/_whoami", headers=headers)
    assert r.json()["role"] == "owner"
    assert (await rights_api.post(f"/api/perm/{MEMBERS_MANAGE}", headers=headers)).status_code == 200


async def test_ownership_without_a_membership_row_is_still_refused(rights_api, club, maker):
    """`clubs.owner_id` decides the role, but access itself is the membership row: a pointer
    with no row in `club_members` opens nothing."""
    user = await make_user(maker, 42, "Ann")  # no ClubMember row at all
    async with maker() as session:
        row = await session.get(Club, club.id)
        row.owner_id = user.id
        await session.commit()
    raw = sign_init_data({"id": 42, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])
    opened = await rights_api.post("/api/session", json={"init_data": raw})
    headers = club_headers(opened.json()["token"], club.id)
    assert (await rights_api.get("/api/_whoami", headers=headers)).status_code == 403


async def test_a_demoted_moderator_loses_the_rights_on_the_next_request(
    rights_api, club, maker
):
    headers = await sign_in(rights_api, club, maker, role="moderator")
    assert (
        await rights_api.post(f"/api/perm/{MEMBERS_MANAGE}", headers=headers)
    ).status_code == 403  # moderators never had member management
    assert (
        await rights_api.post("/api/perm/club.settings.manage", headers=headers)
    ).status_code == 200
    async with maker() as session:
        user = await session.scalar(
            select(User)
            .join(ExternalProvider, ExternalProvider.user_id == User.id)
            .where(
                ExternalProvider.provider == "telegram",
                ExternalProvider.ext_id == "42",
            )
        )
        member = await session.get(ClubMember, (club.id, user.id))
        member.role = "member"
        await session.commit()
    assert (
        await rights_api.post("/api/perm/club.settings.manage", headers=headers)
    ).status_code == 403


# --- access is the membership row, not the group -------------------------------------------------


@pytest.mark.parametrize("status", ["left", "kicked"])
async def test_someone_telegram_says_left_the_group_can_still_enter_through_her_membership(
    status, rights_api, club, maker, fake_api
):
    fake_api.chat_member(status)
    headers = await sign_in(rights_api, club, maker)
    raw = sign_init_data({"id": 42, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])
    opened = await rights_api.post("/api/session", json={"init_data": raw})
    assert opened.status_code == 200
    assert [c["id"] for c in opened.json()["clubs"]] == [club.id]
    r = await rights_api.get("/api/_whoami", headers=headers)
    assert r.status_code == 200
    assert r.json()["role"] == "member"
    # And Telegram was never asked: the group's answer plays no part in app access.
    assert fake_api.get_chat_member_calls == 0


async def test_a_telegram_outage_does_not_block_the_session_or_club_routes(
    rights_api, club, maker, fake_api
):
    fake_api.chat_member_error = RuntimeError("down")
    headers = await sign_in(rights_api, club, maker)
    r = await rights_api.get("/api/_whoami", headers=headers)
    assert r.status_code == 200


async def test_selecting_a_club_she_does_not_belong_to_is_403_and_writes_no_membership(
    rights_api, club, maker
):
    raw = sign_init_data({"id": 42, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])
    opened = await rights_api.post("/api/session", json={"init_data": raw})
    r = await rights_api.post(
        "/api/session/club",
        json={"club_id": club.id},
        headers={"Authorization": f"Bearer {opened.json()['token']}"},
    )
    assert r.status_code == 403
    async with maker() as session:
        user = await session.scalar(
            select(User)
            .join(ExternalProvider, ExternalProvider.user_id == User.id)
            .where(
                ExternalProvider.provider == "telegram",
                ExternalProvider.ext_id == "42",
            )
        )
        # The session open created her account; the refused entry wrote no membership.
        assert user is not None
        assert await session.get(ClubMember, (club.id, user.id)) is None


async def test_entering_a_club_answers_the_role_and_never_a_new_token(
    rights_api, club, maker
):
    headers = await sign_in(rights_api, club, maker, role="moderator")
    token = headers["Authorization"].removeprefix("Bearer ")
    r = await rights_api.post(
        "/api/session/club",
        json={"club_id": club.id},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["club"]["id"] == club.id
    assert body["role"] == "moderator"
    assert set(body["permissions"]) == set(MODERATOR_PERMISSIONS)
    assert "token" not in body


# --- the development fake user carries no rights of its own --------------------------------------


@pytest.fixture
async def quiet_club(maker):
    """A club whose owner is somebody else: the fake user can only ever be an ordinary member."""
    async with maker() as session:
        owner = User(first_name="Real Owner")
        session.add(owner)
        await session.flush()
        row = Club(
            tg_chat_id=None, title="Quiet Club", locale="en",
            invite_code="quiet-code", owner_id=owner.id,
        )
        session.add(row)
        await session.flush()
        session.add(ClubMember(club_id=row.id, user_id=owner.id, role="owner"))
        await session.commit()
        return row


async def test_the_development_fake_user_is_not_an_owner_by_being_fake(
    rights_api, quiet_club, maker, fake_api, env
):
    from server.config import get_settings

    await make_club_user(maker, quiet_club.id, 1, "Dev")  # an ordinary member row
    env.setenv("DEV_FAKE_USER", '{"id":1,"first_name":"Dev"}')
    get_settings.cache_clear()
    opened = await rights_api.post("/api/session", json={"init_data": ""})
    assert opened.status_code == 200
    assert opened.json()["user"]["first_name"] == "Dev"
    headers = club_headers(opened.json()["token"], quiet_club.id)
    r = await rights_api.get("/api/_whoami", headers=headers)
    assert r.status_code == 200
    assert r.json()["role"] == "member"
    assert (
        await rights_api.post(f"/api/perm/{MEMBERS_MANAGE}", headers=headers)
    ).status_code == 403


async def test_the_development_fake_user_is_an_owner_only_when_the_row_says_so(
    rights_api, quiet_club, maker, fake_api, env
):
    from server.config import get_settings

    await make_club_owner(maker, quiet_club, 1, "Dev")  # the row says owner
    env.setenv("DEV_FAKE_USER", '{"id":1,"first_name":"Dev"}')
    get_settings.cache_clear()
    opened = await rights_api.post("/api/session", json={"init_data": ""})
    assert opened.status_code == 200
    headers = club_headers(opened.json()["token"], quiet_club.id)
    assert (
        await rights_api.post(f"/api/perm/{MEMBERS_MANAGE}", headers=headers)
    ).status_code == 200


# --- the permission table itself ------------------------------------------------------------------


def test_the_role_matrix_is_exactly_the_documented_one():
    assert set(permissions_for("owner")) == set(ALL_PERMISSIONS)
    assert set(permissions_for("moderator")) == {
        "club.settings.read",
        "club.settings.manage",
        "club.books.manage",
        "club.readings.manage",
        "club.readings.announce",
    }
    assert permissions_for("member") == ()
    assert permissions_for("bogus") == ()