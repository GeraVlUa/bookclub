"""User settings: language, time zone and display name, global across clubs.

Language priority is user setting -> Telegram language_code -> club locale -> English. The
club's own language still drives group announcements; the user's time zone only overrides
what the app displays, never how the server reads a club's wall-clock time.
"""

import httpx2
import pytest
from sqlalchemy import select

from server.db.models import Club, ClubUser, User, UserSetting
from tests.conftest import REQUIRED_ENV, bearer, make_club_user, sign_init_data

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


async def create_club(
    api, user_id: int = ADMIN, *, locale: str = "en", timezone: str = "Europe/Kyiv",
    language_code: str | None = None,
) -> dict:
    r = await api.post(
        "/api/clubs",
        json={
            "init_data": init_data(user_id, language_code=language_code),
            "title": "Gossip Club",
            "locale": locale,
            "timezone": timezone,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


async def enter(api, user_id: int, club_id: int, language_code: str | None = None):
    return await api.post(
        "/api/session/club",
        json={"init_data": init_data(user_id, language_code=language_code), "club_id": club_id},
    )


async def test_timezones_dictionary_is_public_and_limited(api):
    r = await api.get("/api/timezones")
    assert r.status_code == 200
    assert set(r.json()) == {"UTC", "Europe/Kyiv", "Europe/Berlin"}


async def test_session_locale_prefers_user_setting_then_telegram_then_club(api):
    # Club is Ukrainian; Telegram says English; no user setting yet.
    created = await create_club(api, locale="uk", language_code="en")
    assert created["locale"] == "en"
    assert created["user"]["display_name"] == "Ann"
    headers = bearer(created["token"])

    patched = await api.patch("/api/users/me/settings", json={"locale": "uk"}, headers=headers)
    assert patched.status_code == 200
    assert patched.json()["locale"] == "uk"

    entered = await enter(api, ADMIN, created["club"]["id"], language_code="en")
    assert entered.json()["locale"] == "uk"

    # Clearing the user's setting falls back to Telegram's language, not the club's.
    cleared = await api.patch("/api/users/me/settings", json={"locale": None}, headers=headers)
    assert cleared.json()["locale"] == "en"


async def test_telegram_language_code_is_stored_and_used_without_a_user_setting(api, maker):
    created = await create_club(api, locale="en", language_code="uk-UA")
    assert created["locale"] == "uk"
    async with maker() as session:
        user = await session.scalar(select(User).where(User.tg_user_id == ADMIN))
        assert user.language_code == "uk-UA"


async def test_club_locale_is_the_fallback_when_telegram_says_nothing(api):
    created = await create_club(api, locale="uk")
    assert created["locale"] == "uk"


async def test_session_payload_carries_clubs_and_can_create(api, maker):
    created = await create_club(api)
    headers = bearer(created["token"])
    second = await create_club(api, user_id=500, language_code=None)
    # Make the first user a member of the second club too.
    async with maker() as session:
        user = await session.scalar(select(User).where(User.tg_user_id == ADMIN))
        session.add(ClubUser(club_id=second["club"]["id"], user_id=user.id))
        await session.commit()

    entered = await enter(api, ADMIN, created["club"]["id"])
    body = entered.json()
    assert body["can_create"] is True
    assert {c["id"] for c in body["clubs"]} == {created["club"]["id"], second["club"]["id"]}


async def test_user_timezone_overrides_display_but_not_the_clubs_own_timezone(api, maker):
    created = await create_club(api, timezone="Europe/Kyiv")
    headers = bearer(created["token"])
    club_id = created["club"]["id"]
    assert created["timezone"] == "Europe/Kyiv"
    assert created["club"]["timezone"] == "Europe/Kyiv"

    patched = await api.patch(
        "/api/users/me/settings", json={"timezone": "Europe/Berlin"}, headers=headers
    )
    assert patched.json()["timezone"] == "Europe/Berlin"

    entered = await enter(api, ADMIN, club_id)
    assert entered.json()["timezone"] == "Europe/Berlin"
    assert entered.json()["club"]["timezone"] == "Europe/Kyiv"

    cleared = await api.patch("/api/users/me/settings", json={"timezone": None}, headers=headers)
    assert cleared.json()["timezone"] == "Europe/Kyiv"


async def test_unknown_timezone_is_refused_and_nothing_is_saved(api, maker):
    created = await create_club(api)
    headers = bearer(created["token"])
    r = await api.patch(
        "/api/users/me/settings", json={"timezone": "America/New_York"}, headers=headers
    )
    assert r.status_code == 422
    async with maker() as session:
        assert await session.scalar(select(UserSetting).where(UserSetting.key == "timezone")) is None


async def test_invalid_locale_is_refused(api):
    created = await create_club(api)
    headers = bearer(created["token"])
    assert (
        await api.patch("/api/users/me/settings", json={"locale": "fr"}, headers=headers)
    ).status_code == 422


async def test_display_name_defaults_to_telegram_name_and_can_be_changed_and_cleared(api, maker):
    created = await create_club(api, user_id=ADMIN, language_code="uk")
    headers = bearer(created["token"])
    assert created["user"]["first_name"] == "Ann"
    assert created["user"]["display_name"] == "Ann"

    saved = await api.patch(
        "/api/users/me/settings", json={"display_name": "  Наталя  "}, headers=headers
    )
    assert saved.json()["display_name"] == "Наталя"
    assert (await api.get("/api/users/me", headers=headers)).json()["display_name"] == "Наталя"

    entered = await enter(api, ADMIN, created["club"]["id"])
    assert entered.json()["user"]["display_name"] == "Наталя"

    chooser = await api.post(
        "/api/session", json={"init_data": init_data(ADMIN, language_code="uk")}
    )
    assert chooser.json()["user"]["display_name"] == "Наталя"

    cleared = await api.patch("/api/users/me/settings", json={"display_name": ""}, headers=headers)
    assert cleared.json()["display_name"] == "Ann"


async def test_display_name_shows_in_home_participants(api, maker):
    created = await create_club(api)
    club_id = created["club"]["id"]
    admin_id = created["user"]["id"]
    olya = await make_club_user(maker, club_id, MEMBER, "Оля")
    async with maker() as session:
        session.add(UserSetting(user_id=olya.id, key="display_name", value="Олечка"))
        await session.commit()
    # The admin creates a reading through the API and both join it.
    from decimal import Decimal
    from tests.conftest import make_book, make_reading
    from server.db.models import Participation, Progress

    book = await make_book(maker, club_id)
    reading = await make_reading(maker, club_id, book.id)
    headers = bearer(created["token"])
    async with maker() as session:
        for user_id, pct in ((admin_id, 20), (olya.id, 40)):
            part = Participation(
                club_id=club_id, reading_id=reading.id, user_id=user_id
            )
            session.add(part)
            await session.flush()
            session.add(
                Progress(
                    club_id=club_id, participation_id=part.id, pct=Decimal(pct),
                    raw_value=Decimal(pct), raw_unit="percent",
                )
            )
        await session.commit()
    r = await api.get("/api/home", headers=headers)
    assert r.status_code == 200, r.text
    (shown,) = [x for x in r.json()["readings"] if x["reading"]["id"] == reading.id]
    assert shown["others"][0]["first_name"] == "Оля"
    assert shown["others"][0]["display_name"] == "Олечка"


async def test_settings_endpoints_require_a_session(api):
    assert (await api.get("/api/users/me/settings")).status_code == 401
    assert (await api.patch("/api/users/me/settings", json={"locale": "uk"})).status_code == 401


async def test_club_settings_accept_only_the_dictionary_timezones(api):
    created = await create_club(api)
    headers = bearer(created["token"])
    ok = await api.patch("/api/clubs/current", json={"timezone": "Europe/Berlin"}, headers=headers)
    assert ok.status_code == 200
    bad = await api.patch("/api/clubs/current", json={"timezone": "Europe/Lisbon"}, headers=headers)
    assert bad.status_code == 422
