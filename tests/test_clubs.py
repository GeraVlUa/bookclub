"""Clubs: the chooser, creating, joining by invite code, settings, and linking a group.

Access is the `club_users` row: creation writes one for the creator, an invite code writes one
for the joiner. Linking is the admin act that binds a club to a Telegram group the bot is in;
one chat maps to at most one club.
"""

import httpx2
import pytest
from sqlalchemy import func, select

from server.db.models import ChatInstallation, Club, ClubUser, User
from tests.conftest import (
    REQUIRED_ENV,
    bearer,
    make_club_user,
    make_installation,
    sign_init_data,
)

ADMIN_ID = 42
MEMBER_ID = 101


@pytest.fixture
async def app(maker, env, bot_session, tmp_path):
    from server.api.session import get_session
    from server.main import create_app

    env.setenv("STATIC_DIR", str(tmp_path / "no-such-dist"))
    from server.config import get_settings

    get_settings.cache_clear()
    app = create_app()

    async def override():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = override
    return app


@pytest.fixture
async def api(app):
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def init_data(user_id: int, name: str = "Ann") -> str:
    return sign_init_data({"id": user_id, "first_name": name}, REQUIRED_ENV["BOT_TOKEN"])


async def chooser(api, user_id: int, name: str = "Ann") -> dict:
    r = await api.post("/api/session", json={"init_data": init_data(user_id, name)})
    assert r.status_code == 200, r.text
    return r.json()


async def create_club(
    api,
    user_id: int = ADMIN_ID,
    *,
    title: str = "My Club",
    locale: str = "en",
    timezone: str = "UTC",
    name: str = "Ann",
) -> httpx2.Response:
    return await api.post(
        "/api/clubs",
        json={
            "init_data": init_data(user_id, name),
            "title": title,
            "locale": locale,
            "timezone": timezone,
        },
    )


async def enter_club(api, user_id: int, club_id: int) -> httpx2.Response:
    return await api.post(
        "/api/session/club",
        json={"init_data": init_data(user_id), "club_id": club_id},
    )


async def current_settings(api, headers: dict) -> httpx2.Response:
    return await api.get("/api/clubs/current", headers=headers)


async def clubs_in(maker) -> list[Club]:
    async with maker() as session:
        return list((await session.scalars(select(Club).order_by(Club.id))).all())


async def membership(maker, club_id: int, tg_user_id: int) -> ClubUser | None:
    async with maker() as session:
        user = await session.scalar(select(User).where(User.tg_user_id == tg_user_id))
        if user is None:
            return None
        return await session.get(ClubUser, (club_id, user.id))


# --- the chooser --------------------------------------------------------------------------------


async def test_a_stranger_opens_the_chooser_with_no_clubs_and_may_create(api, maker, bot_session):
    body = await chooser(api, 500, "Nova")
    assert body["user"]["first_name"] == "Nova"
    assert body["clubs"] == []
    assert body["can_create"] is True
    assert "token" not in body
    # Pure database work: the chooser never asks Telegram who this is.
    assert bot_session.get_chat_member_calls == 0
    async with maker() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 1


async def test_the_chooser_lists_only_the_callers_clubs_oldest_first(api, maker, club):
    second = Club(tg_chat_id=None, title="Second", locale="en", invite_code="second-code")
    async with maker() as session:
        session.add(second)
        await session.flush()
        nova = User(tg_user_id=500, first_name="Nova")
        other = User(tg_user_id=501, first_name="Other")
        session.add_all([nova, other])
        await session.flush()
        session.add_all(
            [
                ClubUser(club_id=club.id, user_id=nova.id),
                ClubUser(club_id=second.id, user_id=nova.id),
                ClubUser(club_id=club.id, user_id=other.id),
            ]
        )
        await session.commit()
    body = await chooser(api, 500, "Nova")
    assert [c["id"] for c in body["clubs"]] == [club.id, second.id]
    # Nothing sensitive on the chooser's club briefs.
    assert all("invite_code" not in c for c in body["clubs"])


async def test_can_create_follows_the_users_flag(api, maker):
    assert (await chooser(api, 500))["can_create"] is True
    async with maker() as session:
        user = await session.scalar(select(User).where(User.tg_user_id == 500))
        user.is_club_creator = False
        await session.commit()
    assert (await chooser(api, 500))["can_create"] is False


# --- creating a club ----------------------------------------------------------------------------


async def test_creating_a_club_returns_a_working_session_and_an_invite_code(api, maker, bot_session):
    r = await create_club(api, title="  Gossip Club  ", locale="uk", timezone="Europe/Kyiv")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["club"]["title"] == "Gossip Club"
    assert body["club"]["locale"] == "uk"
    assert body["club"]["timezone"] == "Europe/Kyiv"
    assert body["club"]["tg_chat_id"] is None
    # An unlinked club has no Telegram source of rights: the creator enters as stored admin.
    assert body["is_admin"] is True
    assert body["locale"] == "uk"
    assert bot_session.get_chat_member_calls == 0

    headers = bearer(body["token"])
    settings = await current_settings(api, headers)
    assert settings.status_code == 200
    code = settings.json()["invite_code"]
    assert isinstance(code, str) and len(code) >= 16
    assert settings.json()["invite_link"] == (
        f"https://t.me/bookclub_test_bot/app?startapp=join_{code}"
    )
    assert settings.json()["tg_chat_id"] is None
    assert settings.json()["linked_chat_title"] is None

    async with maker() as session:
        club = await session.get(Club, body["club"]["id"])
        assert club.invite_code == code
        assert club.tg_chat_id is None
        user = await session.scalar(select(User).where(User.tg_user_id == ADMIN_ID))
        row = await session.get(ClubUser, (club.id, user.id))
        assert row.role == "admin"

    listed = await chooser(api, ADMIN_ID)
    assert [c["id"] for c in listed["clubs"]] == [body["club"]["id"]]


async def test_two_clubs_get_different_invite_codes(api):
    first = (await create_club(api, 500, title="One")).json()["token"]
    second = (await create_club(api, 501, title="Two")).json()["token"]
    codes = {
        (await current_settings(api, bearer(first))).json()["invite_code"],
        (await current_settings(api, bearer(second))).json()["invite_code"],
    }
    assert len(codes) == 2


async def test_club_creation_is_refused_when_the_flag_is_off(api, maker):
    await chooser(api, 500)
    async with maker() as session:
        user = await session.scalar(select(User).where(User.tg_user_id == 500))
        user.is_club_creator = False
        await session.commit()
    before = len(await clubs_in(maker))
    r = await create_club(api, 500, title="Nope")
    assert r.status_code == 403
    assert len(await clubs_in(maker)) == before
    assert "token" not in r.json()


@pytest.mark.parametrize(
    "fields",
    [
        {"title": "   "},
        {"timezone": "Not/AZone"},
        {"locale": "fr"},
        {"title": ""},
    ],
)
async def test_invalid_club_fields_are_refused_and_nothing_is_written(api, maker, fields):
    body = {"init_data": init_data(500), "title": "Club", "locale": "en", "timezone": "UTC"}
    body.update(fields)
    r = await api.post("/api/clubs", json=body)
    assert r.status_code == 422
    assert await clubs_in(maker) == []


# --- joining by invite code ---------------------------------------------------------------------


async def test_joining_by_invite_code_adds_a_member_who_can_enter(api, maker, club):
    r = await api.post(
        "/api/clubs/join",
        json={"init_data": init_data(500, "Nova"), "code": club.invite_code},
    )
    assert r.status_code == 200, r.text
    assert r.json()["club"]["id"] == club.id
    row = await membership(maker, club.id, 500)
    assert row is not None and row.role == "member"
    listed = await chooser(api, 500, "Nova")
    assert [c["id"] for c in listed["clubs"]] == [club.id]
    entered = await enter_club(api, 500, club.id)
    assert entered.status_code == 200
    assert entered.json()["club"]["id"] == club.id


async def test_an_invite_code_is_trimmed_before_lookup(api, club):
    r = await api.post(
        "/api/clubs/join",
        json={"init_data": init_data(500), "code": f"  {club.invite_code}  "},
    )
    assert r.status_code == 200


async def test_joining_twice_is_idempotent_and_keeps_the_existing_role(api, maker, club):
    admin = await make_club_user(maker, club.id, 500, "Nova", role="admin")
    for _ in range(2):
        r = await api.post(
            "/api/clubs/join",
            json={"init_data": init_data(500, "Nova"), "code": club.invite_code},
        )
        assert r.status_code == 200
    async with maker() as session:
        rows = list(
            (
                await session.scalars(
                    select(ClubUser).where(ClubUser.club_id == club.id, ClubUser.user_id == admin.id)
                )
            ).all()
        )
    assert len(rows) == 1
    assert rows[0].role == "admin"


async def test_an_unknown_invite_code_is_404_and_writes_nothing(api, maker):
    r = await api.post(
        "/api/clubs/join",
        json={"init_data": init_data(500, "Nova"), "code": "not-a-real-code"},
    )
    assert r.status_code == 404
    async with maker() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 0
        assert await session.scalar(select(func.count()).select_from(ClubUser)) == 0


async def test_a_club_without_an_invite_code_cannot_be_joined_by_null_or_empty(api, maker):
    async with maker() as session:
        session.add(Club(tg_chat_id=None, title="Legacy", locale="en", invite_code=None))
        await session.commit()
    for code in ("", None):
        body = {"init_data": init_data(500), "code": code}
        r = await api.post("/api/clubs/join", json=body)
        assert r.status_code == 422
    assert await membership(maker, 1, 500) is None


# --- club settings (admin) ----------------------------------------------------------------------


async def test_an_unlinked_clubs_creator_reads_and_updates_settings_without_telegram(api, bot_session):
    created = (await create_club(api, title="Old")).json()
    headers = bearer(created["token"])
    before = bot_session.get_chat_member_calls
    original_code = (await current_settings(api, headers)).json()["invite_code"]
    r = await api.patch(
        "/api/clubs/current",
        json={"title": "New", "locale": "uk", "timezone": "Europe/Kyiv"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["title"], body["locale"], body["timezone"]) == ("New", "uk", "Europe/Kyiv")
    assert body["invite_code"] == original_code
    assert bot_session.get_chat_member_calls == before  # stored role, no Telegram call
    # A partial patch leaves the rest alone.
    partial = await api.patch("/api/clubs/current", json={"title": "Newest"}, headers=headers)
    assert partial.json()["locale"] == "uk" and partial.json()["timezone"] == "Europe/Kyiv"
    assert (await current_settings(api, headers)).json()["title"] == "Newest"


async def sign_in_linked(api, club, maker, user_id: int) -> dict:
    await make_club_user(maker, club.id, user_id)
    r = await enter_club(api, user_id, club.id)
    assert r.status_code == 200, r.text
    return bearer(r.json()["token"])


async def test_a_plain_member_cannot_read_or_change_settings(api, club, maker, bot_session):
    from server.auth import membership as membership_cache

    bot_session.chat_member("member", chat_id=club.tg_chat_id, user_id=MEMBER_ID)
    membership_cache.clear_cache()
    headers = await sign_in_linked(api, club, maker, MEMBER_ID)
    assert (await current_settings(api, headers)).status_code == 403
    assert (
        await api.patch("/api/clubs/current", json={"title": "Hijacked"}, headers=headers)
    ).status_code == 403
    async with maker() as session:
        assert (await session.get(Club, club.id)).title == "Test Club"


async def test_invalid_settings_patch_is_refused(api):
    created = (await create_club(api)).json()
    headers = bearer(created["token"])
    for body in ({"title": "  "}, {"timezone": "Nowhere"}, {"locale": "de"}):
        assert (await api.patch("/api/clubs/current", json=body, headers=headers)).status_code == 422


# --- linkable chats -----------------------------------------------------------------------------


@pytest.fixture
async def admin_headers(api, club, maker, bot_session):
    from server.auth import membership as membership_cache

    bot_session.chat_member("administrator", chat_id=club.tg_chat_id, user_id=ADMIN_ID)
    membership_cache.clear_cache()
    return await sign_in_linked(api, club, maker, ADMIN_ID)


async def test_linkable_chats_are_active_installations_the_caller_administers(
    api, club, admin_headers, maker, bot_session
):
    await make_installation(maker, -2001, "Group One")
    await make_installation(maker, -2002, "Group Two")
    other = Club(tg_chat_id=-2003, title="Other", locale="en", invite_code="other-code")
    async with maker() as session:
        session.add(other)
        await session.commit()
    await make_installation(maker, -2003, "Already Linked")
    removed = await make_installation(maker, -2004, "Removed")
    async with maker() as session:
        row = await session.get(ChatInstallation, removed.id)
        row.removed_at = func.now()
        await session.commit()

    bot_session.chat_member("administrator", chat_id=-2001, user_id=ADMIN_ID)
    bot_session.chat_member("member", chat_id=-2002, user_id=ADMIN_ID)
    bot_session.chat_member("administrator", chat_id=-2003, user_id=ADMIN_ID)
    bot_session.chat_member("administrator", chat_id=-2004, user_id=ADMIN_ID)

    r = await api.get("/api/clubs/linkable-chats", headers=admin_headers)
    assert r.status_code == 200
    assert r.json() == [{"tg_chat_id": -2001, "title": "Group One"}]


async def test_a_plain_member_cannot_list_linkable_chats(api, club, maker, bot_session):
    from server.auth import membership as membership_cache

    bot_session.chat_member("member", chat_id=club.tg_chat_id, user_id=MEMBER_ID)
    membership_cache.clear_cache()
    headers = await sign_in_linked(api, club, maker, MEMBER_ID)
    assert (await api.get("/api/clubs/linkable-chats", headers=headers)).status_code == 403


# --- linking and unlinking ----------------------------------------------------------------------


async def test_an_unlinked_clubs_admin_links_and_unlinks_a_chat(api, maker, bot_session):
    from server.auth import membership as membership_cache

    created = (await create_club(api, ADMIN_ID)).json()
    headers = bearer(created["token"])
    club_id = created["club"]["id"]
    await make_installation(maker, -3001, "Linked Group")
    bot_session.chat_member("administrator", chat_id=-3001, user_id=ADMIN_ID)

    linked = await api.patch("/api/clubs/current/link", json={"tg_chat_id": -3001}, headers=headers)
    assert linked.status_code == 200, linked.text
    assert linked.json()["tg_chat_id"] == -3001
    assert linked.json()["linked_chat_title"] == "Linked Group"
    async with maker() as session:
        assert (await session.get(Club, club_id)).tg_chat_id == -3001

    # Now the club is linked: rights come from Telegram, and the stored role no longer decides.
    membership_cache.clear_cache()
    bot_session.chat_member("member", chat_id=-3001, user_id=ADMIN_ID)
    membership_cache.clear_cache()
    assert (await current_settings(api, headers)).status_code == 403

    bot_session.chat_member("administrator", chat_id=-3001, user_id=ADMIN_ID)
    membership_cache.clear_cache()
    assert (await current_settings(api, headers)).status_code == 200
    unlinked = await api.patch(
        "/api/clubs/current/link", json={"tg_chat_id": None}, headers=headers
    )
    assert unlinked.status_code == 200
    assert unlinked.json()["tg_chat_id"] is None
    assert unlinked.json()["linked_chat_title"] is None
    async with maker() as session:
        assert (await session.get(Club, club_id)).tg_chat_id is None

    # Unlinked again: the stored role decides once more, without asking Telegram.
    membership_cache.clear_cache()
    bot_session.chat_member("member", chat_id=-3001, user_id=ADMIN_ID)
    assert (await current_settings(api, headers)).status_code == 200
    # The chat is free to link again; the list filters by the caller's Telegram admin answer.
    bot_session.chat_member("administrator", chat_id=-3001, user_id=ADMIN_ID)
    membership_cache.clear_cache()
    linkable = await api.get("/api/clubs/linkable-chats", headers=headers)
    assert linkable.json() == [{"tg_chat_id": -3001, "title": "Linked Group"}]


async def test_linking_a_chat_the_bot_is_not_in_is_404(api, bot_session):
    created = (await create_club(api, ADMIN_ID)).json()
    headers = bearer(created["token"])
    r = await api.patch("/api/clubs/current/link", json={"tg_chat_id": -9999}, headers=headers)
    assert r.status_code == 404
    assert (await current_settings(api, headers)).json()["tg_chat_id"] is None


async def test_linking_a_chat_where_the_bot_was_removed_is_404(api, maker):
    created = (await create_club(api, ADMIN_ID)).json()
    headers = bearer(created["token"])
    row = await make_installation(maker, -3002, "Gone Group")
    async with maker() as session:
        (await session.get(ChatInstallation, row.id)).removed_at = func.now()
        await session.commit()
    r = await api.patch("/api/clubs/current/link", json={"tg_chat_id": -3002}, headers=headers)
    assert r.status_code == 404


async def test_linking_requires_telegram_admin_rights_in_the_target_chat(
    api, maker, bot_session
):
    created = (await create_club(api, ADMIN_ID)).json()
    headers = bearer(created["token"])
    await make_installation(maker, -3003, "Someone Elses Group")
    bot_session.chat_member("member", chat_id=-3003, user_id=ADMIN_ID)
    r = await api.patch("/api/clubs/current/link", json={"tg_chat_id": -3003}, headers=headers)
    assert r.status_code == 403
    assert (await current_settings(api, headers)).json()["tg_chat_id"] is None


async def test_a_chat_already_linked_to_another_club_cannot_be_claimed_again(
    api, club, maker, bot_session
):
    created = (await create_club(api, ADMIN_ID)).json()
    headers = bearer(created["token"])
    await make_installation(maker, club.tg_chat_id, "Test Club Group")
    bot_session.chat_member("administrator", chat_id=club.tg_chat_id, user_id=ADMIN_ID)
    r = await api.patch(
        "/api/clubs/current/link", json={"tg_chat_id": club.tg_chat_id}, headers=headers
    )
    assert r.status_code == 409
    assert (await current_settings(api, headers)).json()["tg_chat_id"] is None


async def test_a_plain_member_cannot_link_or_unlink(api, club, maker, bot_session):
    from server.auth import membership as membership_cache

    bot_session.chat_member("member", chat_id=club.tg_chat_id, user_id=MEMBER_ID)
    membership_cache.clear_cache()
    headers = await sign_in_linked(api, club, maker, MEMBER_ID)
    await make_installation(maker, -3004, "Target")
    bot_session.chat_member("administrator", chat_id=-3004, user_id=MEMBER_ID)
    assert (
        await api.patch("/api/clubs/current/link", json={"tg_chat_id": -3004}, headers=headers)
    ).status_code == 403
    assert (
        await api.patch("/api/clubs/current/link", json={"tg_chat_id": None}, headers=headers)
    ).status_code == 403


# --- clubs are isolated from each other ---------------------------------------------------------


async def test_a_token_is_scoped_to_one_club_and_settings_follow_it(api, maker):
    one = (await create_club(api, 500, title="One")).json()
    two = (await create_club(api, 501, title="Two")).json()
    headers_one = bearer(one["token"])
    headers_two = bearer(two["token"])
    assert (await current_settings(api, headers_one)).json()["title"] == "One"
    assert (await current_settings(api, headers_two)).json()["title"] == "Two"
    await api.patch("/api/clubs/current", json={"title": "One Renamed"}, headers=headers_one)
    assert (await current_settings(api, headers_one)).json()["title"] == "One Renamed"
    assert (await current_settings(api, headers_two)).json()["title"] == "Two"


async def test_a_member_of_two_clubs_sees_both_in_the_chooser_and_enters_each_separately(
    api, maker, club
):
    created = (await create_club(api, 500, title="Mine")).json()
    await api.post(
        "/api/clubs/join",
        json={"init_data": init_data(500), "code": club.invite_code},
    )
    listed = await chooser(api, 500)
    assert {c["id"] for c in listed["clubs"]} == {club.id, created["club"]["id"]}
    for club_id in (club.id, created["club"]["id"]):
        r = await enter_club(api, 500, club_id)
        assert r.status_code == 200
        assert r.json()["club"]["id"] == club_id
        assert "token" in r.json()
