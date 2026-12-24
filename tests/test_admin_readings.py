"""Creating, correcting and cancelling readings, and announcing a new one in the group.

Every refusal test is paired with a success elsewhere in this file that sends the same request
without the one thing under test, so a refusal cannot be passing for some other reason."""

from datetime import date, datetime, timezone

import httpx2
import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage
from sqlalchemy import func, select

from server.auth.tokens import issue_token
from server.config import get_settings
from server.db.models import Book, Club, ClubMember, ExternalProvider, User, Reading
from server.bot.announce import announce_reading
from server.db.queries.readings import active_club_readings
from tests.conftest import (
    REQUIRED_ENV,
    club_headers,
    make_club_owner,
    my_member_id,
    sign_init_data,
    sign_in as club_sign_in,
)

ADMIN_ID, MEMBER_ID = 42, 43

BASE = {
    "group_label": "Група А",
    "starts_on": "2027-01-06",
    "ends_on": "2027-02-03",
    "discussion_at": "2027-02-03T19:00:00+02:00",
}


@pytest.fixture
async def db(maker):
    async with maker() as session:
        yield session


@pytest.fixture
async def app(maker, env, bot_session, tmp_path):
    from server.api.session import get_session
    from server.main import create_app

    env.setenv("STATIC_DIR", str(tmp_path / "no-such-dist"))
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


async def sign_in(api, user_id: int, club=None, maker=None) -> dict:
    return await club_sign_in(api, user_id, club=club, maker=maker)


@pytest.fixture
async def admin(api, club, maker):
    """The club's owner: the role, not any Telegram answer, is what opens the admin routes."""
    await make_club_owner(maker, club, ADMIN_ID, "Ann")
    return await sign_in(api, ADMIN_ID, club=club, maker=maker)


@pytest.fixture
async def member(api, club, bot_session, maker):
    return await sign_in(api, MEMBER_ID, club=club, maker=maker)  # plain member


@pytest.fixture
async def other_club(maker):
    """A second club with an owner of its own, and her token."""
    async with maker() as session:
        person = User(first_name="Zoe")
        session.add(person)
        await session.flush()
        session.add(
            ExternalProvider(
                user_id=person.id, provider="telegram", ext_id="900"
            )
        )
        row = Club(tg_chat_id=-1002, title="Another Club", locale="en",
                   owner_id=person.id)
        session.add(row)
        await session.flush()
        session.add(ClubMember(club_id=row.id, user_id=person.id, role="owner"))
        await session.commit()
    row.admin_headers = club_headers(issue_token(get_settings(), person.id), row.id)
    return row


async def make_book(maker, club_id: int, title: str = "Твоя вина") -> Book:
    async with maker() as session:
        book = Book(club_id=club_id, title=title, author="М. Р.", pages=300)
        session.add(book)
        await session.commit()
        return book


@pytest.fixture
async def book(maker, club):
    return await make_book(maker, club.id)


@pytest.fixture
async def foreign_book(maker, other_club):
    return await make_book(maker, other_club.id, title="Чужа книга")


async def make_reading(maker, club_id: int, book_id: int, **fields) -> Reading:
    async with maker() as session:
        row = Reading(club_id=club_id, book_id=book_id, status="planned", **fields)
        session.add(row)
        await session.commit()
        return row


@pytest.fixture
async def reading(maker, club, book):
    return await make_reading(
        maker, club.id, book.id, group_label="Група А",
        starts_on=date(2027, 1, 6), ends_on=date(2027, 2, 3),
    )


async def fresh(maker, reading_id: int) -> Reading:
    """The row as the database holds it now, read through a session of its own."""
    async with maker() as session:
        return await session.get(Reading, reading_id)


async def count_readings(maker) -> int:
    async with maker() as session:
        return await session.scalar(select(func.count()).select_from(Reading))


# --- creating ------------------------------------------------------------------------------------


async def test_an_admin_creates_a_reading(api, admin, book, club, db):
    r = await api.post("/api/admin/readings", json={"book_id": book.id, **BASE}, headers=admin)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "planned"
    assert (body["book_id"], body["group_label"]) == (book.id, "Група А")
    assert body["starts_on"] == "2027-01-06" and body["ends_on"] == "2027-02-03"
    row = await db.get(Reading, body["id"])
    assert row.club_id == club.id
    assert row.discussion_at.utcoffset().total_seconds() == 0  # stored as an instant
    assert row.discussion_at.isoformat() == "2027-02-03T17:00:00+00:00"
    creator = await db.get(User, row.created_by)
    provider = await db.scalar(
        select(ExternalProvider).where(
            ExternalProvider.user_id == creator.id,
            ExternalProvider.provider == "telegram",
        )
    )
    assert provider.ext_id == str(ADMIN_ID)


async def test_two_parallel_readings_of_one_book_are_two_rows(api, admin, book, maker):
    for label in ("Група А", "Група Б"):
        r = await api.post(
            "/api/admin/readings",
            json={"book_id": book.id, **BASE, "group_label": label},
            headers=admin,
        )
        assert r.status_code == 201
    assert await count_readings(maker) == 2


async def test_ends_on_before_starts_on_is_rejected(api, admin, book, maker):
    r = await api.post(
        "/api/admin/readings",
        json={"book_id": book.id, **BASE, "ends_on": "2027-01-01"},
        headers=admin,
    )
    assert r.status_code == 422
    assert await count_readings(maker) == 0


async def test_a_one_day_reading_is_allowed(api, admin, book):
    r = await api.post(
        "/api/admin/readings",
        json={"book_id": book.id, **BASE, "ends_on": BASE["starts_on"]},
        headers=admin,
    )
    assert r.status_code == 201


async def test_a_discussion_time_without_a_zone_is_rejected(api, admin, book, maker):
    r = await api.post(
        "/api/admin/readings",
        json={"book_id": book.id, **BASE, "discussion_at": "2027-02-03T19:00:00"},
        headers=admin,
    )
    assert r.status_code == 422  # an instant is needed; a wall-clock time is a guess
    assert await count_readings(maker) == 0


async def test_a_status_other_than_planned_or_finished_cannot_be_created(api, admin, book):
    for status in ("active", "cancelled", "bogus"):
        r = await api.post(
            "/api/admin/readings",
            json={"book_id": book.id, **BASE, "status": status},
            headers=admin,
        )
        assert r.status_code == 422, status


async def test_a_blank_group_label_means_no_label(api, admin, book):
    r = await api.post(
        "/api/admin/readings",
        json={"book_id": book.id, **BASE, "group_label": "   "},
        headers=admin,
    )
    assert r.status_code == 201
    assert r.json()["group_label"] is None


# Spec 8, stage 2: backdated readings are how the club's history gets imported.
async def test_a_backdated_reading_is_accepted_as_finished(api, admin, book):
    r = await api.post(
        "/api/admin/readings",
        json={
            "book_id": book.id, "group_label": "2025",
            "starts_on": "2025-03-01", "ends_on": "2025-03-28",
            "discussion_at": "2025-03-28T19:00:00+02:00", "status": "finished",
        },
        headers=admin,
    )
    assert r.status_code == 201 and r.json()["status"] == "finished"
    assert r.json()["announced"] is False


async def test_a_reading_cannot_point_at_another_club_book(
    api, admin, foreign_book, book, maker
):
    r = await api.post(
        "/api/admin/readings", json={"book_id": foreign_book.id, **BASE}, headers=admin
    )
    assert r.status_code == 404
    assert await count_readings(maker) == 0
    # The same request with the club's own book is fine.
    ok = await api.post("/api/admin/readings", json={"book_id": book.id, **BASE}, headers=admin)
    assert ok.status_code == 201


async def test_a_book_that_does_not_exist_is_404(api, admin):
    r = await api.post("/api/admin/readings", json={"book_id": 99999, **BASE}, headers=admin)
    assert r.status_code == 404


# --- correcting ----------------------------------------------------------------------------------


async def test_the_discussion_date_can_be_corrected(api, admin, reading, maker):
    r = await api.patch(
        f"/api/admin/readings/{reading.id}",
        json={"discussion_at": "2027-02-10T20:30:00+02:00"},
        headers=admin,
    )
    assert r.status_code == 200
    row = await fresh(maker, reading.id)
    assert row.discussion_at.isoformat() == "2027-02-10T18:30:00+00:00"
    # Fields that were not sent are untouched.
    assert (row.group_label, str(row.starts_on), str(row.ends_on)) == (
        "Група А", "2027-01-06", "2027-02-03",
    )


async def test_the_label_and_window_can_be_corrected_and_the_label_cleared(
    api, admin, reading, maker
):
    r = await api.patch(
        f"/api/admin/readings/{reading.id}",
        json={"group_label": "Група В", "starts_on": "2027-01-10", "ends_on": "2027-02-14"},
        headers=admin,
    )
    assert r.status_code == 200
    row = await fresh(maker, reading.id)
    assert (row.group_label, str(row.starts_on), str(row.ends_on)) == (
        "Група В", "2027-01-10", "2027-02-14",
    )
    cleared = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"group_label": None}, headers=admin
    )
    assert cleared.status_code == 200
    assert (await fresh(maker, reading.id)).group_label is None


async def test_a_correction_cannot_make_the_window_end_before_it_starts(
    api, admin, reading, maker
):
    # Only starts_on is sent, so the two dates are compared against the stored ends_on.
    r = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"starts_on": "2027-03-01"}, headers=admin
    )
    assert r.status_code == 422
    assert str((await fresh(maker, reading.id)).starts_on) == "2027-01-06"
    # Premise: moving it to a day that is still before ends_on is fine.
    ok = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"starts_on": "2027-01-20"}, headers=admin
    )
    assert ok.status_code == 200


async def test_a_correction_cannot_remove_the_window(api, admin, reading, maker):
    r = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"ends_on": None}, headers=admin
    )
    assert r.status_code == 422
    assert str((await fresh(maker, reading.id)).ends_on) == "2027-02-03"


async def test_a_correction_cannot_name_fields_it_may_not_change(
    api, admin, reading, foreign_book, maker
):
    r = await api.patch(
        f"/api/admin/readings/{reading.id}",
        json={"book_id": foreign_book.id, "club_id": 999, "status": "finished"},
        headers=admin,
    )
    row = await fresh(maker, reading.id)
    # Refused loudly rather than ignored, and none of the three took effect.
    assert r.status_code == 422
    assert (row.book_id, row.club_id, row.status) == (reading.book_id, reading.club_id, "planned")


async def test_a_reading_that_does_not_exist_is_404_to_correct(api, admin):
    r = await api.patch("/api/admin/readings/99999", json={"group_label": "x"}, headers=admin)
    assert r.status_code == 404


# --- the discussion time is the club's wall clock ------------------------------------------------
# The club sits in Europe/Kyiv: UTC+2 in winter, UTC+3 in summer. Kyiv changes clocks at 01:00 UTC
# on the last Sunday of March (03:00 -> 04:00, so 03:xx never happens) and of October
# (04:00 -> 03:00, so 03:xx happens twice). The 2027 dates are 28 March and 31 October.


async def set_zone(maker, club_id: int, name: str) -> None:
    async with maker() as session:
        row = await session.get(Club, club_id)
        row.timezone = name
        await session.commit()


@pytest.fixture
async def kyiv(maker, club):
    await set_zone(maker, club.id, "Europe/Kyiv")


def wall(when: str) -> dict:
    """A reading body that carries the discussion as a wall-clock time, not as an instant."""
    body = {k: v for k, v in BASE.items() if k != "discussion_at"}
    return {**body, "discussion_at_local": when}


@pytest.mark.parametrize(
    ("typed", "utc"),
    [
        ("2027-02-03T19:00:00", "2027-02-03T17:00:00+00:00"),  # winter: +02:00
        ("2027-07-15T19:00:00", "2027-07-15T16:00:00+00:00"),  # summer: +03:00
    ],
)
async def test_a_wall_clock_time_is_read_in_the_clubs_zone(
    api, admin, book, kyiv, club, maker, typed, utc
):
    r = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **wall(typed)}, headers=admin
    )
    assert r.status_code == 201
    assert datetime.fromisoformat(r.json()["discussion_at"]) == datetime.fromisoformat(utc)
    row = await fresh(maker, r.json()["id"])
    assert row.discussion_at.isoformat() == utc
    # And the bot's announcement, which renders in the club's zone, says what was typed.
    async with maker() as session:
        from server.bot.announce import announcement_text

        text = announcement_text("en", await session.get(Club, club.id), await session.get(Book, book.id), row)
    assert typed[:10] + " 19:00" in text


async def test_a_wall_clock_time_and_the_equivalent_instant_land_on_the_same_moment(
    api, admin, book, kyiv, maker
):
    # The same typed 19:00 on the same day, sent both ways, must land on one instant.
    wall_r = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **wall("2027-07-15T19:00:00")}, headers=admin
    )
    instant_r = await api.post(
        "/api/admin/readings",
        json={"book_id": book.id, **BASE, "discussion_at": "2027-07-15T19:00:00+03:00"},
        headers=admin,
    )
    assert wall_r.status_code == instant_r.status_code == 201
    stored = [(await fresh(maker, r.json()["id"])).discussion_at for r in (wall_r, instant_r)]
    assert stored[0] == stored[1]


async def test_the_zone_is_the_clubs_not_utc(api, admin, book, club, maker):
    # Same request as the winter case above, but the club is on UTC (the column default).
    r = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **wall("2027-02-03T19:00:00")}, headers=admin
    )
    assert r.status_code == 201
    assert (await fresh(maker, r.json()["id"])).discussion_at.isoformat() == "2027-02-03T19:00:00+00:00"


async def test_giving_both_discussion_fields_is_refused_and_says_which(
    api, admin, book, kyiv, maker
):
    r = await api.post(
        "/api/admin/readings",
        json={"book_id": book.id, **BASE, "discussion_at_local": "2027-02-03T19:00:00"},
        headers=admin,
    )
    assert r.status_code == 422
    assert "not both" in r.text and "discussion_at_local" in r.text and "discussion_at or" in r.text
    assert await count_readings(maker) == 0
    # Either one alone is fine (the two tests above and the baseline create).
    assert (
        await api.post("/api/admin/readings", json={"book_id": book.id, **BASE}, headers=admin)
    ).status_code == 201


async def test_a_wall_clock_time_that_carries_a_zone_is_refused(api, admin, book, kyiv, maker):
    for typed in ("2027-02-03T19:00:00Z", "2027-02-03T19:00:00+05:00"):
        r = await api.post(
            "/api/admin/readings", json={"book_id": book.id, **wall(typed)}, headers=admin
        )
        assert r.status_code == 422, typed
        assert r.json()["detail"][0]["type"] == "timezone_naive", typed  # not some other 422
    assert await count_readings(maker) == 0


@pytest.mark.parametrize(
    ("typed", "utc"),
    [
        ("2027-02-10T20:30:00", "2027-02-10T18:30:00+00:00"),  # winter
        ("2027-07-15T20:30:00", "2027-07-15T17:30:00+00:00"),  # summer
    ],
)
async def test_a_correction_reads_the_wall_clock_in_the_clubs_zone_too(
    api, admin, reading, kyiv, maker, typed, utc
):
    r = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"discussion_at_local": typed}, headers=admin
    )
    assert r.status_code == 200
    assert (await fresh(maker, reading.id)).discussion_at.isoformat() == utc
    assert datetime.fromisoformat(r.json()["discussion_at"]) == datetime.fromisoformat(utc)


async def test_a_correction_with_both_discussion_fields_is_refused(api, admin, reading, kyiv, maker):
    r = await api.patch(
        f"/api/admin/readings/{reading.id}",
        json={"discussion_at": "2027-02-10T20:30:00+02:00", "discussion_at_local": "2027-02-10T20:30:00"},
        headers=admin,
    )
    assert r.status_code == 422
    assert "not both" in r.text and "discussion_at_local" in r.text and "discussion_at or" in r.text
    assert (await fresh(maker, reading.id)).discussion_at is None


async def test_a_correction_can_clear_the_discussion_with_the_wall_clock_field(
    api, admin, reading, kyiv, maker
):
    ok = await api.patch(
        f"/api/admin/readings/{reading.id}",
        json={"discussion_at_local": "2027-02-10T20:30:00"},
        headers=admin,
    )
    assert ok.status_code == 200 and (await fresh(maker, reading.id)).discussion_at is not None
    cleared = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"discussion_at_local": None}, headers=admin
    )
    assert cleared.status_code == 200
    assert (await fresh(maker, reading.id)).discussion_at is None


async def test_a_correction_that_does_not_mention_the_discussion_leaves_it_alone(
    api, admin, reading, kyiv, maker
):
    await api.patch(
        f"/api/admin/readings/{reading.id}",
        json={"discussion_at_local": "2027-02-10T20:30:00"},
        headers=admin,
    )
    r = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"group_label": "Група В"}, headers=admin
    )
    assert r.status_code == 200
    assert (await fresh(maker, reading.id)).discussion_at.isoformat() == "2027-02-10T18:30:00+00:00"


# The rule for a time that does not exist, or exists twice: refuse it, by name. A person typing
# 03:30 on those two nights has made a mistake or is guessing which of two hours she means, and a
# discussion is the one event where a silent hour of drift means someone arrives at the wrong
# time. `zoneinfo` would not refuse: for the missing hour `fold=0` returns the offset from before
# the jump and quietly lands an hour later on the wall clock (03:30 -> 04:30), and for the
# repeated hour `fold=0` picks the first pass without telling anyone.


@pytest.mark.parametrize(
    ("typed", "utc"),
    [
        ("2027-03-28T02:59:00", "2027-03-28T00:59:00+00:00"),  # last minute before the jump, +02
        ("2027-03-28T04:00:00", "2027-03-28T01:00:00+00:00"),  # first minute after it, +03
        ("2027-10-31T02:59:00", "2027-10-30T23:59:00+00:00"),  # last unambiguous minute, +03
        ("2027-10-31T04:00:00", "2027-10-31T02:00:00+00:00"),  # first unambiguous minute after, +02
    ],
)
async def test_the_minutes_either_side_of_a_clock_change_are_accepted(
    api, admin, book, kyiv, maker, typed, utc
):
    r = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **wall(typed)}, headers=admin
    )
    assert r.status_code == 201
    assert (await fresh(maker, r.json()["id"])).discussion_at.isoformat() == utc


async def test_a_time_in_the_hour_that_spring_forward_skips_is_refused(
    api, admin, book, reading, kyiv, maker
):
    # 2027-03-28 in Kyiv: the clocks go from 03:00 straight to 04:00, so 03:30 never happens.
    before = await count_readings(maker)
    r = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **wall("2027-03-28T03:30:00")}, headers=admin
    )
    assert r.status_code == 422
    assert "does not exist" in r.text and "2027-03-28T03:30:00" in r.text
    assert await count_readings(maker) == before
    patched = await api.patch(
        f"/api/admin/readings/{reading.id}",
        json={"discussion_at_local": "2027-03-28T03:30:00"},
        headers=admin,
    )
    assert patched.status_code == 422 and "does not exist" in patched.text
    assert (await fresh(maker, reading.id)).discussion_at is None


async def test_a_time_in_the_hour_that_autumn_repeats_is_refused(
    api, admin, book, reading, kyiv, maker
):
    # 2027-10-31 in Kyiv: the clocks go from 04:00 back to 03:00, so 03:30 happens twice.
    before = await count_readings(maker)
    r = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **wall("2027-10-31T03:30:00")}, headers=admin
    )
    assert r.status_code == 422
    assert "twice" in r.text and "discussion_at" in r.text
    assert await count_readings(maker) == before
    patched = await api.patch(
        f"/api/admin/readings/{reading.id}",
        json={"discussion_at_local": "2027-10-31T03:30:00"},
        headers=admin,
    )
    assert patched.status_code == 422 and "twice" in patched.text
    assert (await fresh(maker, reading.id)).discussion_at is None


async def test_the_same_wall_time_on_an_ordinary_night_is_fine(api, admin, book, kyiv, maker):
    # 03:30 on the Sunday a week earlier is neither skipped nor repeated.
    r = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **wall("2027-03-21T03:30:00")}, headers=admin
    )
    assert r.status_code == 201


@pytest.mark.parametrize("name", ["Not/AZone", "", "../../etc/passwd", "Europe"])
async def test_a_club_zone_that_zoneinfo_does_not_know_is_a_refusal_not_a_500(
    api, admin, book, club, maker, name
):
    await set_zone(maker, club.id, name)
    r = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **wall("2027-02-03T19:00:00")}, headers=admin
    )
    assert r.status_code == 422
    assert "time zone" in r.text
    assert await count_readings(maker) == 0
    # A caller that already holds an instant is not affected by the bad zone.
    ok = await api.post("/api/admin/readings", json={"book_id": book.id, **BASE}, headers=admin)
    assert ok.status_code == 201


# --- cancelling ----------------------------------------------------------------------------------


async def test_cancelling_keeps_the_row(api, admin, reading, db):
    r = await api.delete(f"/api/admin/readings/{reading.id}", headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    row = await db.get(Reading, reading.id)
    assert row is not None and row.status == "cancelled"
    # Nothing else about it changed: the club keeps what was planned.
    assert (row.book_id, row.group_label, str(row.starts_on)) == (
        reading.book_id, "Група А", "2027-01-06",
    )


async def test_cancelling_twice_is_not_an_error_and_a_cancelled_reading_stays_cancelled(
    api, admin, reading, maker
):
    first = await api.delete(f"/api/admin/readings/{reading.id}", headers=admin)
    again = await api.delete(f"/api/admin/readings/{reading.id}", headers=admin)
    assert first.status_code == again.status_code == 200
    assert again.json()["status"] == "cancelled"
    assert await count_readings(maker) == 1


async def test_a_cancelled_reading_is_not_a_missing_one_and_cannot_be_corrected(
    api, admin, reading
):
    await api.delete(f"/api/admin/readings/{reading.id}", headers=admin)
    gone = await api.patch("/api/admin/readings/99999", json={"group_label": "x"}, headers=admin)
    cancelled = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"group_label": "x"}, headers=admin
    )
    assert gone.status_code == 404
    assert cancelled.status_code == 409  # it exists; it just may not be edited any more


async def test_later_queries_leave_cancelled_readings_out_but_the_row_is_there(
    api, admin, reading, book, club, maker, db
):
    other = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **BASE, "group_label": "Б"}, headers=admin
    )
    await api.delete(f"/api/admin/readings/{reading.id}", headers=admin)
    visible = (await db.scalars(active_club_readings(club.id))).all()
    assert [r.id for r in visible] == [other.json()["id"]]
    assert await count_readings(maker) == 2


async def test_a_finished_reading_cannot_be_cancelled(api, admin, book, maker):
    made = await api.post(
        "/api/admin/readings",
        json={"book_id": book.id, **BASE, "status": "finished"},
        headers=admin,
    )
    r = await api.delete(f"/api/admin/readings/{made.json()['id']}", headers=admin)
    assert r.status_code == 409  # history is not undone by one mistaken request
    assert (await fresh(maker, made.json()["id"])).status == "finished"
    # Premise: a planned reading cancels fine (test_cancelling_keeps_the_row).


# --- who may do this -----------------------------------------------------------------------------


async def test_a_plain_member_can_do_none_of_this(api, member, reading, book, maker):
    created = await api.post(
        "/api/admin/readings", json={"book_id": book.id, **BASE}, headers=member
    )
    patched = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"group_label": "Хакер"}, headers=member
    )
    cancelled = await api.delete(f"/api/admin/readings/{reading.id}", headers=member)
    assert (created.status_code, patched.status_code, cancelled.status_code) == (403, 403, 403)
    row = await fresh(maker, reading.id)
    assert (row.group_label, row.status) == ("Група А", "planned")
    assert await count_readings(maker) == 1


async def test_no_token_is_401(api, reading, book):
    assert (await api.post("/api/admin/readings", json={"book_id": book.id, **BASE})).status_code == 401
    assert (await api.patch(f"/api/admin/readings/{reading.id}", json={})).status_code == 401
    assert (await api.delete(f"/api/admin/readings/{reading.id}")).status_code == 401


async def test_an_admin_demoted_in_the_club_loses_the_rights_at_once(
    api, admin, reading, club, maker
):
    """Rights are the stored role: demoting her in `club_members` ends the admin routes on the
    very next request. Telegram's answer about the group plays no part."""
    ok = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"group_label": "x"}, headers=admin
    )
    assert ok.status_code == 200
    demoted = await my_member_id(maker, ADMIN_ID)
    original = await my_member_id(maker, 1)  # the fixture's original owner takes it back
    async with maker() as session:
        member_row = await session.get(ClubMember, (club.id, demoted))
        member_row.role = "member"
        (await session.get(Club, club.id)).owner_id = original
        await session.commit()
    denied = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"group_label": "y"}, headers=admin
    )
    assert denied.status_code == 403


# --- clubs are isolated --------------------------------------------------------------------------


async def test_another_clubs_admin_cannot_correct_or_cancel_a_reading_by_its_id(
    api, admin, other_club, reading, maker
):
    patched = await api.patch(
        f"/api/admin/readings/{reading.id}",
        json={"group_label": "Захоплено"},
        headers=other_club.admin_headers,
    )
    cancelled = await api.delete(
        f"/api/admin/readings/{reading.id}", headers=other_club.admin_headers
    )
    missing = await api.patch(
        "/api/admin/readings/99999", json={"group_label": "x"}, headers=other_club.admin_headers
    )
    # Indistinguishable from a reading that does not exist.
    assert patched.status_code == cancelled.status_code == missing.status_code == 404
    row = await fresh(maker, reading.id)
    assert (row.group_label, row.status) == ("Група А", "planned")
    # Premise: the same request from the reading's own club's admin is not a 404.
    own = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"group_label": "Своя"}, headers=admin
    )
    assert own.status_code == 200


async def test_a_reading_is_created_in_the_callers_club_even_if_the_book_is_named_by_id(
    api, other_club, club, book, foreign_book, maker
):
    own = await api.post(
        "/api/admin/readings",
        json={"book_id": foreign_book.id, **BASE},
        headers=other_club.admin_headers,
    )
    assert own.status_code == 201
    stolen = await api.post(
        "/api/admin/readings",
        json={"book_id": book.id, **BASE},
        headers=other_club.admin_headers,
    )
    assert stolen.status_code == 404
    row = await fresh(maker, own.json()["id"])
    assert row.club_id == other_club.id


# --- the announcement (written for stage 4, driven directly: no route sends it yet) -------------


def an_announcement(club, *, title="Твоя вина", author="М. Р.", label="Група А", **fields):
    """Unsaved rows are enough: the announcement only reads them."""
    book = Book(id=7, club_id=club.id, title=title, author=author)
    row = Reading(
        id=11, club_id=club.id, book_id=7, group_label=label,
        starts_on=date(2027, 1, 6), ends_on=date(2027, 2, 3),
        discussion_at=datetime(2027, 2, 3, 17, 0, tzinfo=timezone.utc), **fields,
    )
    return club, book, row


async def test_creating_a_reading_posts_nothing_to_the_group(api, admin, book, bot_session):
    r = await api.post("/api/admin/readings", json={"book_id": book.id, **BASE}, headers=admin)
    assert r.status_code == 201
    assert bot_session.sent_messages == []
    assert r.json()["announced"] is False  # always false until stage 4 announces


async def test_the_announcement_carries_a_url_button_never_a_web_app_one(club, bot_session):
    sent_id = await announce_reading(*an_announcement(club))
    [sent] = bot_session.sent_messages
    assert sent.chat_id == club.tg_chat_id
    [[button]] = sent.reply_markup.inline_keyboard
    # web_app buttons work only in a private chat; in a group Telegram would not render one.
    assert button.web_app is None
    assert button.url == "https://t.me/bookclub_test_bot/app?startapp=reading_11"
    assert sent_id == sent_message_id(bot_session)


def sent_message_id(session) -> int:
    return session.calls.index(session.sent_messages[0]) + 1  # FakeSession: len(calls) at send


async def test_the_mini_app_name_in_the_link_is_configurable(club, bot_session, env):
    env.setenv("MINI_APP_NAME", "club")
    get_settings.cache_clear()
    await announce_reading(*an_announcement(club))
    [[button]] = bot_session.sent_messages[0].reply_markup.inline_keyboard
    assert button.url == "https://t.me/bookclub_test_bot/club?startapp=reading_11"


async def test_the_announcement_speaks_the_clubs_language(club, bot_session):
    assert club.locale == "ua"  # premise; no member locale is even passed in
    await announce_reading(*an_announcement(club))
    [sent] = bot_session.sent_messages
    assert "Нове читання" in sent.text and "New reading" not in sent.text
    assert "Відкрити" in sent.reply_markup.inline_keyboard[0][0].text


async def test_an_english_club_gets_an_english_announcement(club, bot_session):
    club.locale = "en"
    await announce_reading(*an_announcement(club))
    [sent] = bot_session.sent_messages
    assert "New reading" in sent.text and "Нове читання" not in sent.text


HOSTILE_TITLES = [
    "<b>Bold</b> & <i>co</i> <script>alert(1)</script>",
    "*bold* _it_ `code` [link](https://evil.example) ~s~ ||spoiler||",
    "{ $x } { -term } {{ }} \\ \" '",
    "@everyone /start #tag https://example.com",
    "📚🔥💋" * 90,  # 270 emoji, none of them ASCII, well past any single line
]


@pytest.mark.parametrize("title", HOSTILE_TITLES)
async def test_a_title_reaches_the_group_verbatim_as_plain_text(club, bot_session, title):
    await announce_reading(*an_announcement(club, title=title, label="<i>А</i>"))
    [sent] = bot_session.sent_messages
    assert title in sent.text and "<i>А</i>" in sent.text
    # Plain text: Telegram is told not to interpret markup in what was typed.
    assert sent.parse_mode is None
    assert sent.entities is None


async def test_the_announcement_names_book_author_window_and_discussion_in_club_time(
    club, bot_session
):
    club.timezone = "Europe/Kyiv"  # 17:00 UTC is 19:00 there in February
    await announce_reading(*an_announcement(club))
    [sent] = bot_session.sent_messages
    for expected in ("Твоя вина", "М. Р.", "Група А", "2027-01-06", "2027-02-03", "19:00"):
        assert expected in sent.text, expected


async def test_an_announcement_without_group_author_or_discussion_still_reads_well(
    club, bot_session
):
    _club, book, row = an_announcement(club, title="Без автора", author=None, label=None)
    row.discussion_at = None
    await announce_reading(club, book, row)
    [sent] = bot_session.sent_messages
    assert "Без автора" in sent.text and "None" not in sent.text and "{" not in sent.text


async def test_a_refusal_from_telegram_reaches_the_caller_unchanged(club, bot_session):
    bot_session.send_message_error = TelegramBadRequest(
        method=SendMessage(chat_id=1, text="x"), message="Bad Request: message is too long"
    )
    with pytest.raises(TelegramBadRequest):
        await announce_reading(*an_announcement(club))
