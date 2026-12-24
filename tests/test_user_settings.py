"""User settings: language, time zone and the person's name, global across clubs.

Language priority is user setting -> Telegram language_code -> club locale -> English; the club
fallback applies only when the call carries an `X-Club-Id` the caller is a member of (the
settings endpoints are account-level, so with no club in the request there is no club to fall
back to). The club's own language still drives group announcements; the user's time zone only
overrides what the app displays, never how the server reads a club's wall-clock time.
"""

import httpx2
import pytest
from sqlalchemy import select

from server.db.models import Club, ClubMember, ExternalProvider, User, UserSetting
from tests.conftest import (
    REQUIRED_ENV,
    bearer,
    club_headers,
    make_club_owner,
    make_club_user,
    sign_init_data,
)

ADMIN = 42
MEMBER = 101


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


def init_data(user_id: int, name: str = "Ann", language_code: str | None = None) -> str:
    user = {"id": user_id, "first_name": name}
    if language_code is not None:
        user["language_code"] = language_code
    return sign_init_data(user, REQUIRED_ENV["BOT_TOKEN"])


async def open_session(api, user_id: int, language_code: str | None = None) -> dict:
    r = await api.post("/api/session", json={"init_data": init_data(user_id, language_code=language_code)})
    assert r.status_code == 200, r.text
    return r.json()


async def create_club(
    api, user_id: int = ADMIN, *, locale: str = "en", timezone: str = "Europe/Kyiv",
    language_code: str | None = None,
) -> dict:
    """Create a club as `user_id` through the API and answer its session payload."""
    opened = await open_session(api, user_id, language_code=language_code)
    r = await api.post(
        "/api/clubs",
        json={"title": "Gossip Club", "locale": locale, "timezone": timezone},
        headers=bearer(opened["token"]),
    )
    assert r.status_code == 201, r.text
    body = r.json()
    body["token"] = opened["token"]  # the session open's token; club creation answers none
    return body


async def enter(api, user_id: int, club_id: int, language_code: str | None = None):
    opened = await open_session(api, user_id, language_code=language_code)
    return await api.post(
        "/api/session/club",
        json={"club_id": club_id},
        headers=bearer(opened["token"]),
    )


def settings_headers(token: str, club_id: int | None = None) -> dict:
    headers = bearer(token)
    if club_id is not None:
        headers["X-Club-Id"] = str(club_id)
    return headers


async def put_setting(maker, user_id: int, key: str, value) -> None:
    async with maker() as session:
        session.add(UserSetting(user_id=user_id, key=key, value=value))
        await session.commit()


# --- the time zone dictionary --------------------------------------------------------------------


async def test_timezones_dictionary_is_public_and_limited(api):
    r = await api.get("/api/timezones")
    assert r.status_code == 200
    assert set(r.json()) == {"UTC", "Europe/Kyiv", "Europe/Berlin"}


# --- locale resolution ---------------------------------------------------------------------------


async def test_session_locale_prefers_user_setting_then_telegram_then_club(api, maker):
    # Club is Ukrainian; Telegram says English; no user setting yet.
    created = await create_club(api, locale="ua", language_code="en")
    assert created["locale"] == "en"  # the club's own setting stays as chosen
    assert created["user"]["first_name"] == "Ann"
    assert created["user"]["id"] > 0
    club_id = created["club"]["id"]
    user_id = created["user"]["id"]

    await put_setting(maker, user_id, "locale", "ua")
    entered = await enter(api, ADMIN, club_id, language_code="en")
    assert entered.json()["locale"] == "ua"

    # Clearing the user's setting falls back to Telegram's language, not the club's.
    async with maker() as session:
        row = await session.scalar(
            select(UserSetting).where(UserSetting.user_id == user_id, UserSetting.key == "locale")
        )
        await session.delete(row)
        await session.commit()
    entered = await enter(api, ADMIN, club_id, language_code="en")
    assert entered.json()["locale"] == "en"


async def test_telegram_language_code_is_stored_on_the_provider_row(api, maker):
    created = await create_club(api, locale="en", language_code="uk-UA")
    assert created["locale"] == "ua"
    async with maker() as session:
        user = await session.scalar(
            select(User)
            .join(ExternalProvider, ExternalProvider.user_id == User.id)
            .where(
                ExternalProvider.provider == "telegram",
                ExternalProvider.ext_id == str(ADMIN),
            )
        )
        provider = await session.scalar(
            select(ExternalProvider).where(ExternalProvider.user_id == user.id)
        )
        # Stored verbatim on the identity row, not on the user; normalization happens at
        # resolution time, which is why the session above already answered `ua`.
        assert provider.language_code == "uk-UA"
        assert not hasattr(user, "language_code")


async def test_club_locale_is_the_fallback_when_telegram_says_nothing(api):
    created = await create_club(api, locale="ua")
    assert created["locale"] == "ua"
    entered = await enter(api, ADMIN, created["club"]["id"])
    assert entered.json()["locale"] == "ua"


async def test_session_payload_lists_every_club_the_user_belongs_to(api, maker):
    created = await create_club(api)
    token = created["token"]
    second = await create_club(api, user_id=500, language_code=None)
    # Make the first user a member of the second club too.
    async with maker() as session:
        user = await session.scalar(
            select(User)
            .join(ExternalProvider, ExternalProvider.user_id == User.id)
            .where(
                ExternalProvider.provider == "telegram",
                ExternalProvider.ext_id == str(ADMIN),
            )
        )
        session.add(ClubMember(club_id=second["club"]["id"], user_id=user.id))
        await session.commit()

    entered = await enter(api, ADMIN, created["club"]["id"])
    body = entered.json()
    assert {c["id"] for c in body["clubs"]} == {created["club"]["id"], second["club"]["id"]}
    assert body["role"] == "owner"


# --- the user's own settings endpoints ------------------------------------------------------------


async def test_settings_answer_the_callers_profile_and_can_be_changed(api, maker):
    created = await create_club(api, user_id=ADMIN, language_code="ua")
    token = created["token"]
    headers = settings_headers(token)
    assert created["user"]["first_name"] == "Ann"

    # The profile endpoints answer the account behind the token, with no club in the request.
    me = await api.get("/api/users/me", headers=headers)
    assert me.status_code == 200, me.text
    assert me.json()["first_name"] == "Ann"

    saved = await api.patch(
        "/api/users/me/settings",
        json={"first_name": "  Наталя  ", "last_name": "  Кобиляцька "},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["first_name"] == "Наталя"
    assert saved.json()["last_name"] == "Кобиляцька"

    me = await api.get("/api/users/me", headers=headers)
    assert me.json()["first_name"] == "Наталя"
    assert me.json()["last_name"] == "Кобиляцька"

    # The new name is what every screen shows: the chooser and the club session alike.
    entered = await enter(api, ADMIN, created["club"]["id"], language_code="ua")
    assert entered.json()["user"]["first_name"] == "Наталя"
    chooser = await api.post(
        "/api/session", json={"init_data": init_data(ADMIN, language_code="ua")}
    )
    assert chooser.json()["user"]["first_name"] == "Наталя"

    # Clearing the last name is allowed; the first name is not optional.
    cleared = await api.patch(
        "/api/users/me/settings", json={"last_name": ""}, headers=headers
    )
    assert cleared.json()["last_name"] is None
    assert (
        await api.patch("/api/users/me/settings", json={"first_name": "  "}, headers=headers)
    ).status_code == 422


async def test_settings_locale_falls_back_without_a_club_and_with_one(api, maker):
    """Account-level: no `X-Club-Id` means no club fallback; one she belongs to adds it."""
    # Telegram says nothing here, so the club locale is the only fallback candidate.
    created = await create_club(api, locale="ua")
    token = created["token"]
    club_id = created["club"]["id"]
    user_id = created["user"]["id"]

    # Without the club in the request there is nothing to fall back to: English.
    bare = await api.get("/api/users/me/settings", headers=settings_headers(token))
    assert bare.status_code == 200, bare.text
    assert bare.json()["locale"] == "en"
    # With the club she belongs to, the club's locale is the fallback.
    with_club = await api.get(
        "/api/users/me/settings", headers=settings_headers(token, club_id)
    )
    assert with_club.json()["locale"] == "ua"
    # A club she is not a member of is ignored, exactly like no club at all.
    stranger = await api.get(
        "/api/users/me/settings", headers=settings_headers(token, 999999)
    )
    assert stranger.json()["locale"] == "en"

    # Her own setting outranks everything.
    await put_setting(maker, user_id, "locale", "ua")
    again = await api.get("/api/users/me/settings", headers=settings_headers(token))
    assert again.json()["locale"] == "ua"


async def test_user_timezone_overrides_display_but_not_the_clubs_own_timezone(api, maker):
    created = await create_club(api, timezone="Europe/Kyiv")
    token = created["token"]
    club_id = created["club"]["id"]
    assert created["timezone"] == "Europe/Kyiv"
    assert created["club"]["timezone"] == "Europe/Kyiv"

    patched = await api.patch(
        "/api/users/me/settings", json={"timezone": "Europe/Berlin"},
        headers=settings_headers(token, club_id),
    )
    assert patched.json()["timezone"] == "Europe/Berlin"

    entered = await enter(api, ADMIN, club_id)
    assert entered.json()["timezone"] == "Europe/Berlin"
    assert entered.json()["club"]["timezone"] == "Europe/Kyiv"

    cleared = await api.patch(
        "/api/users/me/settings", json={"timezone": None},
        headers=settings_headers(token, club_id),
    )
    assert cleared.json()["timezone"] == "Europe/Kyiv"  # back to the club's own zone


async def test_unknown_timezone_is_refused_and_nothing_is_saved(api, maker):
    created = await create_club(api)
    headers = settings_headers(created["token"])
    r = await api.patch(
        "/api/users/me/settings", json={"timezone": "America/New_York"}, headers=headers
    )
    assert r.status_code == 422
    async with maker() as session:
        assert await session.scalar(select(UserSetting).where(UserSetting.key == "timezone")) is None


async def test_invalid_locale_is_refused(api):
    created = await create_club(api)
    headers = settings_headers(created["token"])
    assert (
        await api.patch("/api/users/me/settings", json={"locale": "fr"}, headers=headers)
    ).status_code == 422


async def test_settings_endpoints_require_a_session(api):
    assert (await api.get("/api/users/me/settings")).status_code == 401
    assert (await api.patch("/api/users/me/settings", json={"locale": "ua"})).status_code == 401
    assert (await api.get("/api/users/me")).status_code == 401


async def test_a_profile_lookup_needs_a_session_and_hides_nothing_it_should(api, maker):
    """Profiles sit behind the account JWT; an unknown id is 404, another user's email is never
    on a profile."""
    created = await create_club(api)
    token = created["token"]
    olya = await make_club_user(maker, created["club"]["id"], MEMBER, "Оля")
    assert (await api.get(f"/api/users/{olya.id}")).status_code == 401
    found = await api.get(f"/api/users/{olya.id}", headers=settings_headers(token))
    assert found.status_code == 200
    assert found.json() == {
        "id": olya.id, "first_name": "Оля", "last_name": None,
        "username": None, "photo_url": None,
    }
    assert (
        await api.get(f"/api/users/{olya.id + 9999}", headers=settings_headers(token))
    ).status_code == 404


async def test_club_settings_accept_only_the_dictionary_timezones(api, maker):
    created = await create_club(api)
    headers = club_headers(created["token"], created["club"]["id"])
    ok = await api.patch("/api/clubs/current", json={"timezone": "Europe/Berlin"}, headers=headers)
    assert ok.status_code == 200
    bad = await api.patch("/api/clubs/current", json={"timezone": "Europe/Lisbon"}, headers=headers)
    assert bad.status_code == 422