"""Clubs: the chooser, creating, joining by invite code, settings, members, ownership and the
group link.

Access is the `club_members` row: creation writes one for the creator (and points
`clubs.owner_id` at her), an invite code writes one for the joiner. Rights are her stored role,
never Telegram's answer about a group; Telegram is consulted only when linking a club to a group.
"""

import httpx2
import pytest
from sqlalchemy import func, select

from server.db.models import ChatInstallation, Club, ClubMember, ExternalProvider, User
from tests.conftest import (
    REQUIRED_ENV,
    bearer,
    club_headers,
    make_club_owner,
    make_club_user,
    make_installation,
    sign_init_data,
)

OWNER_ID = 1  # the `club` fixture's owner, by Telegram id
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


async def open_session(api, user_id: int, name: str = "Ann") -> dict:
    r = await api.post("/api/session", json={"init_data": init_data(user_id, name)})
    assert r.status_code == 200, r.text
    return r.json()


async def chooser(api, user_id: int, name: str = "Ann") -> dict:
    return await open_session(api, user_id, name)


async def create_club(
    api,
    user_id: int = ADMIN_ID,
    *,
    title: str = "My Club",
    locale: str = "en",
    timezone: str = "UTC",
    name: str = "Ann",
) -> httpx2.Response:
    """Create a club as `user_id`: open the session first (the token is user-only), then POST."""
    opened = await open_session(api, user_id, name)
    return await api.post(
        "/api/clubs",
        json={"title": title, "locale": locale, "timezone": timezone},
        headers=bearer(opened["token"]),
    )


async def enter_club(api, user_id: int, club_id: int) -> httpx2.Response:
    opened = await open_session(api, user_id)
    return await api.post(
        "/api/session/club",
        json={"club_id": club_id},
        headers=bearer(opened["token"]),
    )


async def current_settings(api, headers: dict) -> httpx2.Response:
    return await api.get("/api/clubs/current", headers=headers)


async def clubs_in(maker) -> list[Club]:
    async with maker() as session:
        return list((await session.scalars(select(Club).order_by(Club.id))).all())


async def membership(maker, club_id: int, tg_user_id: int) -> ClubMember | None:
    async with maker() as session:
        user = await session.scalar(
            select(User)
            .join(ExternalProvider, ExternalProvider.user_id == User.id)
            .where(
                ExternalProvider.provider == "telegram",
                ExternalProvider.ext_id == str(tg_user_id),
            )
        )
        if user is None:
            return None
        return await session.get(ClubMember, (club_id, user.id))


async def owner_headers(api, maker, club, tg_user_id: int = ADMIN_ID, name: str = "Ann") -> dict:
    """The headers of an owner of `club` (she may already exist as a member)."""
    await make_club_owner(maker, club, tg_user_id, name)
    opened = await open_session(api, tg_user_id, name)
    return club_headers(opened["token"], club.id)


# --- the chooser --------------------------------------------------------------------------------


async def test_a_stranger_opens_the_chooser_with_no_clubs_and_gets_a_token(api, maker, bot_session):
    body = await chooser(api, 500, "Nova")
    assert body["user"]["first_name"] == "Nova"
    assert body["clubs"] == []
    # The session open itself is what hands out the JWT every later call carries.
    assert isinstance(body["token"], str) and body["token"]
    # Pure database work: the chooser never asks Telegram who this is.
    assert bot_session.get_chat_member_calls == 0
    async with maker() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 1


async def _person(maker, tg_user_id: int, first_name: str) -> User:
    from tests.conftest import make_user

    return await make_user(maker, tg_user_id, first_name)


async def test_the_chooser_lists_only_the_callers_clubs_oldest_first(api, maker, club):
    club_owner = await membership(maker, club.id, OWNER_ID)
    second = Club(tg_chat_id=None, title="Second", locale="en", invite_code="second-code",
                  owner_id=club_owner.user_id)
    nova_user = await _person(maker, 500, "Nova")
    other_user = await _person(maker, 501, "Other")
    async with maker() as session:
        session.add(second)
        await session.flush()
        session.add_all(
            [
                ClubMember(club_id=club.id, user_id=nova_user.id),
                ClubMember(club_id=second.id, user_id=nova_user.id),
                ClubMember(club_id=club.id, user_id=other_user.id),
            ]
        )
        await session.commit()
    body = await chooser(api, 500, "Nova")
    assert [c["id"] for c in body["clubs"]] == [club.id, second.id]
    # Nothing sensitive on the chooser's club briefs.
    assert all("invite_code" not in c for c in body["clubs"])


async def test_restoring_a_session_answers_the_chooser_and_a_working_token(api, club, maker):
    opened = await chooser(api, 500, "Nova")
    await make_club_user(maker, club.id, 500, "Nova")
    r = await api.get("/api/session", headers=bearer(opened["token"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert [c["id"] for c in body["clubs"]] == [club.id]
    assert body["user"]["id"] == opened["user"]["id"]
    # The restored token is a real access token: it opens the club the same way.
    entered = await api.post(
        "/api/session/club", json={"club_id": club.id}, headers=bearer(body["token"])
    )
    assert entered.status_code == 200, entered.text


async def test_restoring_a_session_without_a_token_is_401(api):
    assert (await api.get("/api/session")).status_code == 401


# --- creating a club ----------------------------------------------------------------------------


async def test_creating_a_club_returns_a_session_and_an_invite_code(api, maker, bot_session):
    opened = await open_session(api, ADMIN_ID, "Ann")
    r = await api.post(
        "/api/clubs",
        json={"title": "  Gossip Club  ", "locale": "ua", "timezone": "Europe/Kyiv"},
        headers=bearer(opened["token"]),
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["club"]["title"] == "Gossip Club"
    assert body["club"]["locale"] == "ua"
    assert body["club"]["timezone"] == "Europe/Kyiv"
    assert body["club"]["tg_chat_id"] is None
    # Creation is open: the creator enters as the club's owner, with every permission.
    assert body["role"] == "owner"
    assert set(body["permissions"]) == {
        "club.settings.read",
        "club.settings.manage",
        "club.members.manage",
        "club.group.link",
        "club.books.manage",
        "club.readings.manage",
        "club.readings.announce",
    }
    assert body["locale"] == "ua"
    assert bot_session.get_chat_member_calls == 0  # no Telegram call anywhere in creation
    # Entering a club answers with the role, never with a new token.
    assert "token" not in body

    headers = club_headers(opened["token"], body["club"]["id"])
    settings = await current_settings(api, headers)
    assert settings.status_code == 200
    code = settings.json()["invite_code"]
    assert isinstance(code, str) and len(code) >= 16
    assert settings.json()["invite_link"] == (
        f"https://t.me/bookclub_test_bot/app?startapp=join_{code}"
    )
    assert settings.json()["web_invite_link"] == f"https://example.test/?join={code}"
    assert settings.json()["tg_chat_id"] is None
    assert settings.json()["linked_chat_title"] is None

    async with maker() as session:
        created = await session.get(Club, body["club"]["id"])
        assert created.invite_code == code
        assert created.tg_chat_id is None
        user = await session.scalar(
            select(User)
            .join(ExternalProvider, ExternalProvider.user_id == User.id)
            .where(
                ExternalProvider.provider == "telegram",
                ExternalProvider.ext_id == str(ADMIN_ID),
            )
        )
        assert created.owner_id == user.id
        row = await session.get(ClubMember, (created.id, user.id))
        assert row.role == "owner"

    listed = await chooser(api, ADMIN_ID)
    assert [c["id"] for c in listed["clubs"]] == [body["club"]["id"]]


async def test_creating_a_club_needs_a_token(api):
    r = await api.post("/api/clubs", json={"title": "Nope", "locale": "en", "timezone": "UTC"})
    assert r.status_code == 401


async def test_two_clubs_get_different_invite_codes(api, maker, club):
    opened = await open_session(api, 500, "Nova")
    second = await api.post(
        "/api/clubs",
        json={"title": "Two", "locale": "en", "timezone": "UTC"},
        headers=bearer(opened["token"]),
    )
    assert second.status_code == 201, second.text
    first_headers = await owner_headers(api, maker, club)
    second_headers = club_headers(opened["token"], second.json()["club"]["id"])
    codes = {
        (await current_settings(api, first_headers)).json()["invite_code"],
        (await current_settings(api, second_headers)).json()["invite_code"],
    }
    assert len(codes) == 2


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
    opened = await open_session(api, 500, "Nova")
    body = {"title": "Club", "locale": "en", "timezone": "UTC"}
    body.update(fields)
    r = await api.post("/api/clubs", json=body, headers=bearer(opened["token"]))
    assert r.status_code == 422
    assert await clubs_in(maker) == []


# --- joining by invite code ---------------------------------------------------------------------


async def test_joining_by_invite_code_adds_a_member_who_can_enter(api, maker, club):
    opened = await open_session(api, 500, "Nova")
    r = await api.post(
        "/api/clubs/join",
        json={"code": club.invite_code},
        headers=bearer(opened["token"]),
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
    assert entered.json()["role"] == "member"
    assert entered.json()["permissions"] == []


async def test_joining_needs_a_token(api, club):
    r = await api.post("/api/clubs/join", json={"code": club.invite_code})
    assert r.status_code == 401


async def test_an_invite_code_is_trimmed_before_lookup(api, club):
    opened = await open_session(api, 500, "Nova")
    r = await api.post(
        "/api/clubs/join",
        json={"code": f"  {club.invite_code}  "},
        headers=bearer(opened["token"]),
    )
    assert r.status_code == 200


async def test_joining_twice_is_idempotent_and_keeps_the_existing_role(api, maker, club):
    moderator = await make_club_user(maker, club.id, 500, "Nova", role="moderator")
    opened = await open_session(api, 500, "Nova")
    for _ in range(2):
        r = await api.post(
            "/api/clubs/join",
            json={"code": club.invite_code},
            headers=bearer(opened["token"]),
        )
        assert r.status_code == 200
    async with maker() as session:
        rows = list(
            (
                await session.scalars(
                    select(ClubMember).where(
                        ClubMember.club_id == club.id, ClubMember.user_id == moderator.id
                    )
                )
            ).all()
        )
    assert len(rows) == 1
    assert rows[0].role == "moderator"


async def test_an_unknown_invite_code_is_404_and_writes_nothing(api, maker):
    opened = await open_session(api, 500, "Nova")
    r = await api.post(
        "/api/clubs/join",
        json={"code": "not-a-real-code"},
        headers=bearer(opened["token"]),
    )
    assert r.status_code == 404
    async with maker() as session:
        # The session open created the user; the refused join must not have written a membership.
        assert await session.scalar(select(func.count()).select_from(ClubMember)) == 0


async def test_a_club_without_an_invite_code_cannot_be_joined_by_null_or_empty(api, maker):
    owner = await _person(maker, 700, "Legacy")
    async with maker() as session:
        session.add(Club(tg_chat_id=None, title="Legacy", locale="en", invite_code=None,
                         owner_id=owner.id))
        await session.commit()
    opened = await open_session(api, 500, "Nova")
    for code in ("", None):
        body = {"code": code}
        r = await api.post("/api/clubs/join", json=body, headers=bearer(opened["token"]))
        assert r.status_code == 422
    assert await membership(maker, 1, 500) is None


# --- club settings ------------------------------------------------------------------------------


async def test_an_owner_reads_and_updates_settings_without_telegram(api, maker, club, bot_session):
    headers = await owner_headers(api, maker, club)
    before = bot_session.get_chat_member_calls
    original_code = (await current_settings(api, headers)).json()["invite_code"]
    r = await api.patch(
        "/api/clubs/current",
        json={"title": "New", "locale": "ua", "timezone": "Europe/Kyiv"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["title"], body["locale"], body["timezone"]) == ("New", "ua", "Europe/Kyiv")
    assert body["invite_code"] == original_code
    assert bot_session.get_chat_member_calls == before  # stored role, no Telegram call
    # A partial patch leaves the rest alone.
    partial = await api.patch("/api/clubs/current", json={"title": "Newest"}, headers=headers)
    assert partial.json()["locale"] == "ua" and partial.json()["timezone"] == "Europe/Kyiv"
    assert (await current_settings(api, headers)).json()["title"] == "Newest"


async def test_a_moderator_reads_and_updates_settings(api, maker, club):
    await owner_headers(api, maker, club, ADMIN_ID)
    await make_club_user(maker, club.id, MEMBER_ID, "Member", role="moderator")
    opened = await open_session(api, MEMBER_ID, "Member")
    member_headers = club_headers(opened["token"], club.id)
    assert (await current_settings(api, member_headers)).status_code == 200
    patched = await api.patch(
        "/api/clubs/current", json={"title": "Moderated"}, headers=member_headers
    )
    assert patched.status_code == 200
    assert patched.json()["title"] == "Moderated"
    # But not the member-management or ownership acts.
    assert (
        await api.get("/api/clubs/current/members", headers=member_headers)
    ).status_code == 403


async def test_a_plain_member_cannot_read_or_change_settings(api, club, maker, bot_session):
    await make_club_user(maker, club.id, MEMBER_ID, "Member")
    opened = await open_session(api, MEMBER_ID, "Member")
    headers = club_headers(opened["token"], club.id)
    assert (await current_settings(api, headers)).status_code == 403
    assert (
        await api.patch("/api/clubs/current", json={"title": "Hijacked"}, headers=headers)
    ).status_code == 403
    async with maker() as session:
        assert (await session.get(Club, club.id)).title == "Test Club"


async def test_invalid_settings_patch_is_refused(api, maker, club):
    headers = await owner_headers(api, maker, club)
    for body in ({"title": "  "}, {"timezone": "Nowhere"}, {"locale": "de"}):
        assert (await api.patch("/api/clubs/current", json=body, headers=headers)).status_code == 422


# --- members and roles --------------------------------------------------------------------------


async def test_the_owner_lists_members_with_their_roles(api, maker, club):
    await make_club_user(maker, club.id, MEMBER_ID, "Member")
    headers = await owner_headers(api, maker, club)
    r = await api.get("/api/clubs/current/members", headers=headers)
    assert r.status_code == 200, r.text
    by_user = {m["user_id"]: m for m in r.json()}
    caller = await membership(maker, club.id, ADMIN_ID)
    assert by_user[caller.user_id]["role"] == "owner"
    member = await membership(maker, club.id, MEMBER_ID)
    assert by_user[member.user_id]["role"] == "member"
    assert by_user[member.user_id]["first_name"] == "Member"


async def test_a_moderator_cannot_list_or_change_members(api, maker, club):
    await make_club_user(maker, club.id, MEMBER_ID, "Member", role="moderator")
    await make_club_user(maker, club.id, 102, "Plain")
    opened = await open_session(api, MEMBER_ID, "Member")
    headers = club_headers(opened["token"], club.id)
    assert (await api.get("/api/clubs/current/members", headers=headers)).status_code == 403
    plain = await membership(maker, club.id, 102)
    assert (
        await api.patch(
            f"/api/clubs/current/members/{plain.user_id}", json={"role": "member"}, headers=headers
        )
    ).status_code == 403


async def test_the_owner_promotes_and_demotes_a_member(api, maker, club):
    await make_club_user(maker, club.id, MEMBER_ID, "Member")
    headers = await owner_headers(api, maker, club)
    member = await membership(maker, club.id, MEMBER_ID)
    promoted = await api.patch(
        f"/api/clubs/current/members/{member.user_id}",
        json={"role": "moderator"},
        headers=headers,
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["role"] == "moderator"
    demoted = await api.patch(
        f"/api/clubs/current/members/{member.user_id}",
        json={"role": "member"},
        headers=headers,
    )
    assert demoted.json()["role"] == "member"
    # The owner's own role is not patchable: ownership moves only through the transfer endpoint.
    me = await membership(maker, club.id, ADMIN_ID)  # the caller is clubs.owner_id
    assert (
        await api.patch(
            f"/api/clubs/current/members/{me.user_id}",
            json={"role": "member"},
            headers=headers,
        )
    ).status_code == 409


async def test_changing_the_role_of_a_non_member_is_404(api, maker, club):
    headers = await owner_headers(api, maker, club)
    stranger = await _person(maker, 900, "Stranger")
    r = await api.patch(
        f"/api/clubs/current/members/{stranger.id}",
        json={"role": "moderator"},
        headers=headers,
    )
    assert r.status_code == 404


async def test_the_owner_removes_a_member_and_her_access_ends_at_once(api, maker, club):
    await make_club_user(maker, club.id, MEMBER_ID, "Member")
    headers = await owner_headers(api, maker, club)
    member = await membership(maker, club.id, MEMBER_ID)
    removed = await api.delete(f"/api/clubs/current/members/{member.user_id}", headers=headers)
    assert removed.status_code == 204
    assert await membership(maker, club.id, MEMBER_ID) is None
    # Her own account still opens, but the club is closed to her.
    opened = await open_session(api, MEMBER_ID, "Member")
    restored = await api.get("/api/session", headers=bearer(opened["token"]))
    assert restored.status_code == 200
    assert restored.json()["clubs"] == []
    assert (
        await api.get("/api/clubs/current", headers=club_headers(opened["token"], club.id))
    ).status_code == 403
    assert (await enter_club(api, MEMBER_ID, club.id)).status_code == 403


async def test_the_owner_cannot_remove_herself(api, maker, club):
    headers = await owner_headers(api, maker, club)
    me = await membership(maker, club.id, ADMIN_ID)  # the caller is the owner
    r = await api.delete(f"/api/clubs/current/members/{me.user_id}", headers=headers)
    assert r.status_code == 409
    assert await membership(maker, club.id, ADMIN_ID) is not None


async def test_removing_a_non_member_is_404(api, maker, club):
    headers = await owner_headers(api, maker, club)
    stranger = await _person(maker, 900, "Stranger")
    assert (
        await api.delete(f"/api/clubs/current/members/{stranger.id}", headers=headers)
    ).status_code == 404


# --- ownership ----------------------------------------------------------------------------------


async def test_ownership_transfers_and_the_previous_owner_stays_as_moderator(
    api, maker, club
):
    await make_club_user(maker, club.id, MEMBER_ID, "Member")
    headers = await owner_headers(api, maker, club, ADMIN_ID)
    new_owner = await membership(maker, club.id, MEMBER_ID)
    r = await api.post(
        "/api/clubs/current/ownership",
        json={"user_id": new_owner.user_id},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["club"]["owner_id"] == new_owner.user_id
    assert body["role"] == "owner"
    async with maker() as session:
        assert (await session.get(Club, club.id)).owner_id == new_owner.user_id
        old = await session.get(ClubMember, (club.id, (await membership(maker, club.id, ADMIN_ID)).user_id))
        assert old.role == "moderator"
    # The new owner governs; the old one keeps settings but not the members list.
    opened = await open_session(api, MEMBER_ID, "Member")
    new_headers = club_headers(opened["token"], club.id)
    assert (await current_settings(api, new_headers)).status_code == 200
    assert (
        await api.get("/api/clubs/current/members", headers=new_headers)
    ).status_code == 200
    old_opened = await open_session(api, ADMIN_ID, "Ann")
    old_headers = club_headers(old_opened["token"], club.id)
    assert (await current_settings(api, old_headers)).status_code == 200  # moderator reads settings
    assert (
        await api.get("/api/clubs/current/members", headers=old_headers)
    ).status_code == 403  # ...but no longer manages members


async def test_transferring_ownership_to_yourself_is_409(api, maker, club):
    headers = await owner_headers(api, maker, club)
    me = await membership(maker, club.id, ADMIN_ID)
    r = await api.post(
        "/api/clubs/current/ownership", json={"user_id": me.user_id}, headers=headers
    )
    assert r.status_code == 409


async def test_transferring_ownership_to_a_non_member_is_404(api, maker, club):
    headers = await owner_headers(api, maker, club)
    stranger = await _person(maker, 900, "Stranger")
    r = await api.post(
        "/api/clubs/current/ownership", json={"user_id": stranger.id}, headers=headers
    )
    assert r.status_code == 404


async def test_a_moderator_cannot_transfer_ownership(api, maker, club):
    await make_club_user(maker, club.id, MEMBER_ID, "Member", role="moderator")
    await make_club_user(maker, club.id, 102, "Plain")
    opened = await open_session(api, MEMBER_ID, "Member")
    headers = club_headers(opened["token"], club.id)
    plain = await membership(maker, club.id, 102)
    r = await api.post(
        "/api/clubs/current/ownership", json={"user_id": plain.user_id}, headers=headers
    )
    assert r.status_code == 403


# --- linkable chats -----------------------------------------------------------------------------


@pytest.fixture
async def admin_headers(api, club, maker, bot_session):
    """The club's owner, whose Telegram account administers the linked chat."""
    from server.auth import membership as membership_cache

    bot_session.chat_member("administrator", chat_id=club.tg_chat_id, user_id=ADMIN_ID)
    membership_cache.clear_cache()
    return await owner_headers(api, maker, club, ADMIN_ID)


async def test_linkable_chats_are_active_installations_the_caller_administers(
    api, club, admin_headers, maker, bot_session
):
    await make_installation(maker, -2001, "Group One")
    await make_installation(maker, -2002, "Group Two")
    other_owner = await _person(maker, 901, "Other")
    other = Club(tg_chat_id=-2003, title="Other", locale="en", invite_code="other-code",
                 owner_id=other_owner.id)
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
    await make_club_user(maker, club.id, MEMBER_ID, "Member")
    opened = await open_session(api, MEMBER_ID, "Member")
    headers = club_headers(opened["token"], club.id)
    assert (await api.get("/api/clubs/linkable-chats", headers=headers)).status_code == 403


async def test_linking_needs_a_linked_telegram_account_first(api, maker, club, bot_session):
    """An owner with no Telegram identity cannot link, even with the permission."""
    from server.auth.tokens import issue_token
    from server.config import get_settings

    async with maker() as session:
        owner = User(first_name="NoTelegram")  # no provider row at all
        session.add(owner)
        await session.flush()
        session.add(ClubMember(club_id=club.id, user_id=owner.id, role="owner"))
        await session.commit()
    token = issue_token(get_settings(), owner.id)
    await make_installation(maker, -2005, "Target")
    bot_session.chat_member("administrator", chat_id=-2005, user_id=555)
    res = await api.patch(
        "/api/clubs/current/link", json={"tg_chat_id": -2005},
        headers=club_headers(token, club.id),
    )
    assert res.status_code == 403
    assert "Telegram" in res.json()["detail"]
    async with maker() as session:
        assert (await session.get(Club, club.id)).tg_chat_id == -1001  # unchanged


# --- linking and unlinking ----------------------------------------------------------------------


async def test_an_owner_links_and_unlinks_a_chat(api, maker, club, bot_session):
    headers = await owner_headers(api, maker, club, ADMIN_ID)
    club_id = club.id
    await make_installation(maker, -3001, "Linked Group")
    bot_session.chat_member("administrator", chat_id=-3001, user_id=ADMIN_ID)

    linked = await api.patch("/api/clubs/current/link", json={"tg_chat_id": -3001}, headers=headers)
    assert linked.status_code == 200, linked.text
    assert linked.json()["tg_chat_id"] == -3001
    assert linked.json()["linked_chat_title"] == "Linked Group"
    async with maker() as session:
        assert (await session.get(Club, club_id)).tg_chat_id == -3001

    # Rights are the stored role now: the group's answer changes nothing about the app.
    from server.auth import membership as membership_cache

    membership_cache.clear_cache()
    bot_session.chat_member("member", chat_id=-3001, user_id=ADMIN_ID)
    assert (await current_settings(api, headers)).status_code == 200

    unlinked = await api.patch(
        "/api/clubs/current/link", json={"tg_chat_id": None}, headers=headers
    )
    assert unlinked.status_code == 200
    assert unlinked.json()["tg_chat_id"] is None
    assert unlinked.json()["linked_chat_title"] is None
    async with maker() as session:
        assert (await session.get(Club, club_id)).tg_chat_id is None

    # The chat is free to link again; the list filters by the caller's Telegram admin answer.
    bot_session.chat_member("administrator", chat_id=-3001, user_id=ADMIN_ID)
    membership_cache.clear_cache()
    linkable = await api.get("/api/clubs/linkable-chats", headers=headers)
    assert linkable.json() == [{"tg_chat_id": -3001, "title": "Linked Group"}]


async def test_linking_a_chat_the_bot_is_not_in_is_404(api, maker, club, bot_session):
    headers = await owner_headers(api, maker, club, ADMIN_ID)
    r = await api.patch("/api/clubs/current/link", json={"tg_chat_id": -9999}, headers=headers)
    assert r.status_code == 404
    # The club keeps its own link: a refused attempt changes nothing.
    assert (await current_settings(api, headers)).json()["tg_chat_id"] == -1001


async def test_linking_a_chat_where_the_bot_was_removed_is_404(api, maker, club):
    headers = await owner_headers(api, maker, club, ADMIN_ID)
    row = await make_installation(maker, -3002, "Gone Group")
    async with maker() as session:
        (await session.get(ChatInstallation, row.id)).removed_at = func.now()
        await session.commit()
    r = await api.patch("/api/clubs/current/link", json={"tg_chat_id": -3002}, headers=headers)
    assert r.status_code == 404


async def test_linking_requires_telegram_admin_rights_in_the_target_chat(
    api, maker, club, bot_session
):
    headers = await owner_headers(api, maker, club, ADMIN_ID)
    await make_installation(maker, -3003, "Someone Elses Group")
    bot_session.chat_member("member", chat_id=-3003, user_id=ADMIN_ID)
    r = await api.patch("/api/clubs/current/link", json={"tg_chat_id": -3003}, headers=headers)
    assert r.status_code == 403
    assert (await current_settings(api, headers)).json()["tg_chat_id"] == -1001


async def test_a_chat_already_linked_to_another_club_cannot_be_claimed_again(
    api, club, maker, bot_session
):
    # A second club, owned by someone else, tries to claim the fixture club's chat.
    second_owner = await _person(maker, 500, "Second")
    async with maker() as session:
        second = Club(tg_chat_id=None, title="Second", locale="en",
                      invite_code="second-code", owner_id=second_owner.id)
        session.add(second)
        await session.commit()
    async with maker() as session:
        session.add(ClubMember(club_id=second.id, user_id=second_owner.id, role="owner"))
        await session.commit()
    from server.auth.tokens import issue_token
    from server.config import get_settings

    headers = club_headers(issue_token(get_settings(), second_owner.id), second.id)
    await make_installation(maker, club.tg_chat_id, "Test Club Group")
    bot_session.chat_member("administrator", chat_id=club.tg_chat_id, user_id=500)
    r = await api.patch(
        "/api/clubs/current/link", json={"tg_chat_id": club.tg_chat_id}, headers=headers
    )
    assert r.status_code == 409
    async with maker() as session:
        assert (await session.get(Club, second.id)).tg_chat_id is None


async def test_a_plain_member_cannot_link_or_unlink(api, club, maker, bot_session):
    await make_club_user(maker, club.id, MEMBER_ID, "Member")
    opened = await open_session(api, MEMBER_ID, "Member")
    headers = club_headers(opened["token"], club.id)
    await make_installation(maker, -3004, "Target")
    bot_session.chat_member("administrator", chat_id=-3004, user_id=MEMBER_ID)
    assert (
        await api.patch("/api/clubs/current/link", json={"tg_chat_id": -3004}, headers=headers)
    ).status_code == 403
    assert (
        await api.patch("/api/clubs/current/link", json={"tg_chat_id": None}, headers=headers)
    ).status_code == 403


# --- clubs are isolated from each other ---------------------------------------------------------


async def test_one_token_serves_every_club_and_x_club_id_picks_one(api, maker):
    opened = await open_session(api, 500, "Nova")
    token = opened["token"]
    one = await api.post(
        "/api/clubs", json={"title": "One", "locale": "en", "timezone": "UTC"},
        headers=bearer(token),
    )
    two = await api.post(
        "/api/clubs", json={"title": "Two", "locale": "en", "timezone": "UTC"},
        headers=bearer(token),
    )
    assert one.status_code == two.status_code == 201
    headers_one = club_headers(token, one.json()["club"]["id"])
    headers_two = club_headers(token, two.json()["club"]["id"])
    assert (await current_settings(api, headers_one)).json()["title"] == "One"
    assert (await current_settings(api, headers_two)).json()["title"] == "Two"
    await api.patch("/api/clubs/current", json={"title": "One Renamed"}, headers=headers_one)
    assert (await current_settings(api, headers_one)).json()["title"] == "One Renamed"
    assert (await current_settings(api, headers_two)).json()["title"] == "Two"


async def test_a_member_of_two_clubs_sees_both_in_the_chooser_and_enters_each_separately(
    api, maker, club
):
    created = await create_club(api, 500, title="Mine")
    assert created.status_code == 201
    opened = await open_session(api, 500)
    await api.post(
        "/api/clubs/join",
        json={"code": club.invite_code},
        headers=bearer(opened["token"]),
    )
    listed = await chooser(api, 500)
    assert {c["id"] for c in listed["clubs"]} == {club.id, created.json()["club"]["id"]}
    for club_id in (club.id, created.json()["club"]["id"]):
        r = await enter_club(api, 500, club_id)
        assert r.status_code == 200
        assert r.json()["club"]["id"] == club_id
        # Entering a club answers with the role, never with a new token.
        assert "token" not in r.json()