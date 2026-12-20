"""Recording progress: POST /api/readings/{id}/progress and the page <-> position conversion.

Every refusal test proves its premise in the same test (the same member succeeds once the one
condition under test is met), so a refusal cannot be green because of an earlier check. Positions
are `Decimal` end to end: the conversion cases below are ones where binary floating point and
decimal half-up rounding give different answers.
"""

from datetime import date, datetime, timezone
from decimal import Decimal

import httpx2
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from server.api.session import issue_token
from server.config import get_settings
from server.db.models import Book, Club, Member, Note, Participation, Progress, Reading
from server.db.queries.progress import (
    NotJoined,
    ReadingClosed,
    current_positions_by_reading,
    record_progress,
)
from server.db.queries.readings import ReadingNotFound
from server.progress import UnknownBookLength, to_page, to_pct
from tests.conftest import REQUIRED_ENV, sign_init_data

ME, OLYA = 43, 101


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def book_of(pages: int | None) -> Book:
    return Book(club_id=1, title="Т", pages=pages)


# --- the conversion -----------------------------------------------------------------------------


def test_pages_convert_against_the_page_count():
    assert to_pct(Decimal(216), "page", book_of(432)) == Decimal("50.00")


def test_percent_passes_through():
    assert to_pct(Decimal(50), "percent", book_of(432)) == Decimal("50.00")
    assert to_pct(Decimal(50), "percent", book_of(None)) == Decimal("50.00")


def test_the_result_is_a_two_decimal_decimal():
    pct = to_pct(Decimal(1), "page", book_of(3))
    assert pct == Decimal("33.33") and pct.as_tuple().exponent == -2


@pytest.mark.parametrize(
    "page, pages, expected",
    [
        # Exact ties at the third decimal: half up. Binary floating point rounds these to even
        # (or lands below the tie), so a float implementation gives 3.12, 0.62, 0.12 here.
        (1, 32, "3.13"),
        (2, 320, "0.63"),
        (1, 800, "0.13"),
        # 1.005 is not representable in binary: float rounding gives 1.0.
        (201, 20000, "1.01"),
    ],
)
def test_the_position_rounds_half_up_in_decimal(page, pages, expected):
    assert to_pct(Decimal(page), "page", book_of(pages)) == Decimal(expected)


def test_percent_rounds_half_up_in_decimal():
    assert to_pct(Decimal("1.005"), "percent", book_of(None)) == Decimal("1.01")
    assert to_pct(Decimal("33.335"), "percent", book_of(None)) == Decimal("33.34")


def test_the_position_is_clamped_to_the_book():
    assert to_pct(Decimal(999), "page", book_of(432)) == Decimal("100.00")
    assert to_pct(Decimal(432), "page", book_of(432)) == Decimal("100.00")
    assert to_pct(Decimal(140), "percent", book_of(None)) == Decimal("100.00")
    assert to_pct(Decimal(-5), "page", book_of(432)) == Decimal("0.00")


def test_page_zero_is_not_started_and_any_progress_is_more_than_zero():
    assert to_pct(Decimal(0), "page", book_of(432)) == Decimal("0.00")
    # A page of a huge book rounds to 0.00; that would read back as "not started".
    assert to_pct(Decimal(1), "page", book_of(100000)) == Decimal("0.01")


@pytest.mark.parametrize("pages", [None, 0])
def test_a_page_for_a_book_with_no_page_count_is_rejected(pages):
    assert to_pct(Decimal(30), "percent", book_of(pages)) == Decimal("30.00")  # premise
    with pytest.raises(UnknownBookLength):
        to_pct(Decimal(100), "page", book_of(pages))


def test_minutes_are_refused_because_the_book_has_no_duration():
    assert to_pct(Decimal(216), "page", book_of(432)) == Decimal("50.00")  # premise
    with pytest.raises(UnknownBookLength):
        to_pct(Decimal(216), "minutes", book_of(432))


@pytest.mark.parametrize("pages", [1, 7, 32, 100, 299, 320, 432, 800, 1000, 3333, 9999])
def test_a_page_survives_the_trip_to_a_position_and_back(pages):
    """What she typed is what she sees: no page drifts by one. Holds for every page of any book up
    to 9999 pages (one hundredth of a percent is then under half a page)."""
    book = book_of(pages)
    for page in range(pages + 1):
        assert to_page(to_pct(Decimal(page), "page", book), book) == page


# --- the database -------------------------------------------------------------------------------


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


async def sign_in(api, user_id: int, name: str = "Ann") -> dict:
    raw = sign_init_data({"id": user_id, "first_name": name}, REQUIRED_ENV["BOT_TOKEN"])
    r = await api.post("/api/session", json={"init_data": raw})
    assert r.status_code == 200
    return bearer(r.json()["token"])


@pytest.fixture
async def me(api, club):
    return await sign_in(api, ME)


@pytest.fixture
async def other_club(maker):
    async with maker() as session:
        row = Club(tg_chat_id=-1002, title="Another Club", locale="en")
        session.add(row)
        await session.commit()
        return row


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


@pytest.fixture
async def reading(maker, club):
    return await make_reading(maker, club.id, (await make_book(maker, club.id)).id)


async def my_member_id(maker, tg_user_id: int = ME) -> int:
    async with maker() as session:
        return await session.scalar(select(Member.id).where(Member.tg_user_id == tg_user_id))


async def join(maker, club_id: int, reading_id: int, member_id: int) -> Participation:
    async with maker() as session:
        row = Participation(club_id=club_id, reading_id=reading_id, member_id=member_id)
        session.add(row)
        await session.commit()
        return row


async def rows(maker) -> list[Progress]:
    async with maker() as session:
        return list((await session.scalars(select(Progress).order_by(Progress.id))).all())


def url(reading_id: int) -> str:
    return f"/api/readings/{reading_id}/progress"


def say(value, unit="page") -> dict:
    return {"value": value, "unit": unit}


@pytest.fixture
async def joined(maker, club, me, reading) -> Reading:
    """The caller has joined `reading`."""
    await join(maker, club.id, reading.id, await my_member_id(maker))
    return reading


# --- recording ----------------------------------------------------------------------------------


async def test_recording_a_page_answers_with_the_position_and_the_page(api, me, joined):
    r = await api.post(url(joined.id), json=say(216), headers=me)
    assert r.status_code == 201, r.text
    assert r.json() == {"pct": "50.00", "page": 216}


async def test_what_she_typed_is_kept_beside_the_position(api, me, maker, club, joined):
    await api.post(url(joined.id), json=say(216), headers=me)
    (row,) = await rows(maker)
    assert (row.raw_value, row.raw_unit, row.pct) == (Decimal(216), "page", Decimal("50.00"))
    assert row.club_id == club.id


async def test_each_entry_appends_a_row_and_none_is_updated(api, me, maker, joined):
    for page in (100, 216):
        assert (await api.post(url(joined.id), json=say(page), headers=me)).status_code == 201
    first, second = await rows(maker)
    assert (first.pct, second.pct) == (Decimal("23.15"), Decimal("50.00"))
    assert first.participation_id == second.participation_id


async def test_the_position_goes_out_exactly_as_the_client_can_reproduce_it(api, me, joined):
    assert (await api.post(url(joined.id), json=say(2), headers=me)).json()["pct"] == "0.46"
    r = await api.post(url(joined.id), json=say("12.5", "percent"), headers=me)
    assert r.json() == {"pct": "12.50", "page": 54}


async def test_a_page_beyond_the_book_is_the_end_of_the_book(api, me, maker, joined):
    r = await api.post(url(joined.id), json=say(999), headers=me)
    assert (r.status_code, r.json()) == (201, {"pct": "100.00", "page": 432})
    (row,) = await rows(maker)
    assert (row.raw_value, row.pct) == (Decimal(999), Decimal("100.00"))  # what she typed is kept


async def test_progress_may_go_backwards_and_the_latest_row_wins(api, me, joined):
    await api.post(url(joined.id), json=say(214), headers=me)
    await api.post(url(joined.id), json=say(24), headers=me)
    (shown,) = (await api.get("/api/home", headers=me)).json()["readings"]
    assert shown["my_progress"]["page"] == 24
    assert shown["pace_pct"] == "5.56"


async def test_recording_the_same_page_twice_is_two_rows(api, me, maker, joined):
    for _ in range(2):
        assert (await api.post(url(joined.id), json=say(10), headers=me)).status_code == 201
    assert len(await rows(maker)) == 2


async def test_a_planned_reading_takes_progress(api, me, maker, club):
    ahead = await make_reading(maker, club.id, (await make_book(maker, club.id)).id, status="planned")
    await join(maker, club.id, ahead.id, await my_member_id(maker))
    assert (await api.post(url(ahead.id), json=say(10), headers=me)).status_code == 201


async def test_home_shows_the_recorded_position_to_her_group(api, me, maker, club, joined):
    async with maker() as session:
        olya = Member(club_id=club.id, tg_user_id=OLYA, first_name="Оля")
        session.add(olya)
        await session.commit()
    await join(maker, club.id, joined.id, olya.id)
    olya_headers = bearer(issue_token(get_settings(), olya))
    await api.post(url(joined.id), json=say(216), headers=me)
    (shown,) = (await api.get("/api/home", headers=olya_headers)).json()["readings"]
    assert shown["others"][0]["progress"] == {"pct": "50.00", "page": 216}
    assert shown["pace_pct"] == "50.00"  # the mean of those who have a position: Оля has none


# --- books without a page count -----------------------------------------------------------------


@pytest.mark.parametrize("pages", [None, 0])
async def test_a_page_for_a_book_with_no_page_count_is_400_not_500(api, me, maker, club, pages):
    r = await make_reading(maker, club.id, (await make_book(maker, club.id, pages=pages)).id)
    await join(maker, club.id, r.id, await my_member_id(maker))
    refused = await api.post(url(r.id), json=say(100), headers=me)
    assert refused.status_code == 400
    assert "enter a percentage" in refused.json()["detail"]  # says what to do; a string, not a list
    assert await rows(maker) == []
    # Premise: she is joined and the reading is open: a percentage is taken.
    ok = await api.post(url(r.id), json=say(30, "percent"), headers=me)
    assert (ok.status_code, ok.json()) == (201, {"pct": "30.00", "page": None})


async def test_minutes_are_not_offered_until_a_book_has_a_duration(api, me, maker, joined):
    refused = await api.post(url(joined.id), json=say(120, "minutes"), headers=me)
    assert refused.status_code == 422
    assert isinstance(refused.json()["detail"], list)  # request validation, not our own refusal
    assert await rows(maker) == []
    assert (await api.post(url(joined.id), json=say(120), headers=me)).status_code == 201  # premise


@pytest.mark.parametrize(
    "bad",
    [
        {"value": -1, "unit": "page"},
        {"value": 10, "unit": "furlongs"},
        {"value": "ten", "unit": "page"},
        {"value": 10},
        {"unit": "page"},
    ],
)
async def test_a_malformed_entry_is_422(api, me, maker, joined, bad):
    assert (await api.post(url(joined.id), json=bad, headers=me)).status_code == 422
    assert await rows(maker) == []
    assert (await api.post(url(joined.id), json=say(10), headers=me)).status_code == 201  # premise


# --- she has to have joined, and the round has to be open --------------------------------------


async def test_progress_requires_having_joined(api, me, maker, club, reading):
    refused = await api.post(url(reading.id), json=say(10), headers=me)
    assert refused.status_code == 409
    assert await rows(maker) == []
    assert (await api.post(f"/api/readings/{reading.id}/join", headers=me)).status_code == 201
    assert (await api.post(url(reading.id), json=say(10), headers=me)).status_code == 201


async def test_joining_another_reading_does_not_open_this_one(api, me, maker, club, reading):
    other = await make_reading(maker, club.id, (await make_book(maker, club.id, title="Інша")).id)
    await join(maker, club.id, other.id, await my_member_id(maker))
    assert (await api.post(url(other.id), json=say(10), headers=me)).status_code == 201  # premise
    assert (await api.post(url(reading.id), json=say(10), headers=me)).status_code == 409


@pytest.mark.parametrize("status", ["finished", "cancelled"])
async def test_a_closed_round_takes_no_progress(api, me, maker, joined, status):
    assert (await api.post(url(joined.id), json=say(10), headers=me)).status_code == 201  # premise
    async with maker() as session:
        (await session.get(Reading, joined.id)).status = status
        await session.commit()
    refused = await api.post(url(joined.id), json=say(20), headers=me)
    assert refused.status_code == 409
    assert status in refused.json()["detail"]
    assert len(await rows(maker)) == 1


async def test_a_reading_that_does_not_exist_is_not_found(api, me, joined):
    assert (await api.post(url(joined.id), json=say(10), headers=me)).status_code == 201  # premise
    assert (await api.post(url(joined.id + 1000), json=say(10), headers=me)).status_code == 404


# --- another club -------------------------------------------------------------------------------


async def test_another_clubs_reading_is_not_found(api, me, maker, club, other_club):
    foreign = await make_reading(maker, other_club.id, (await make_book(maker, other_club.id)).id)
    # Premise: one of that club's own members, joined, records there.
    async with maker() as session:
        zoe = Member(club_id=other_club.id, tg_user_id=900, first_name="Zoe")
        session.add(zoe)
        await session.commit()
    await join(maker, other_club.id, foreign.id, zoe.id)
    zoe_headers = bearer(issue_token(get_settings(), zoe))
    assert (await api.post(url(foreign.id), json=say(10), headers=zoe_headers)).status_code == 201
    assert len(await rows(maker)) == 1

    refused = await api.post(url(foreign.id), json=say(20), headers=me)
    assert refused.status_code == 404
    assert refused.json() == (await api.post(url(foreign.id + 1000), json=say(20), headers=me)).json()
    assert len(await rows(maker)) == 1  # only Zoe's


async def test_a_foreign_reading_she_holds_a_participation_in_is_still_not_found(
    api, me, maker, club, other_club
):
    """The foreign reading is on OUR book and the participation is ours: only the reading's own
    club_id says it is not hers to write to."""
    ours = await make_book(maker, club.id)
    foreign = await make_reading(maker, other_club.id, ours.id)
    mine = await my_member_id(maker)
    await join(maker, club.id, foreign.id, mine)
    assert (await api.post(url(foreign.id), json=say(10), headers=me)).status_code == 404
    assert await rows(maker) == []
    # Premise: stamped with our club, the very same reading and participation take the entry.
    async with maker() as session:
        (await session.get(Reading, foreign.id)).club_id = club.id
        await session.commit()
    assert (await api.post(url(foreign.id), json=say(10), headers=me)).status_code == 201


async def test_a_book_of_another_club_is_not_found(api, me, maker, club, other_club):
    """Our reading, our participation, but the reading points at a book stamped with another
    club: that is a reading the home screen would not list either."""
    foreign_book = await make_book(maker, other_club.id)
    r = await make_reading(maker, club.id, foreign_book.id)
    await join(maker, club.id, r.id, await my_member_id(maker))
    assert (await api.post(url(r.id), json=say(10), headers=me)).status_code == 404
    assert await rows(maker) == []
    # Premise: the same reading with a book of our own is recordable.
    async with maker() as session:
        (await session.get(Reading, r.id)).book_id = (await make_book(maker, club.id)).id
        await session.commit()
    assert (await api.post(url(r.id), json=say(10), headers=me)).status_code == 201


async def test_a_participation_of_another_club_is_not_hers(api, me, maker, club, other_club, reading):
    """A row on our reading and our member stamped with another club: not hers to write against."""
    await join(maker, other_club.id, reading.id, await my_member_id(maker))
    refused = await api.post(url(reading.id), json=say(10), headers=me)
    assert refused.status_code == 409
    assert await rows(maker) == []
    # Premise: stamped with our club, the same participation takes the entry.
    async with maker() as session:
        (await session.scalar(select(Participation))).club_id = club.id
        await session.commit()
    assert (await api.post(url(reading.id), json=say(10), headers=me)).status_code == 201


async def test_the_row_is_stamped_with_the_members_club(api, me, maker, club, joined):
    await api.post(url(joined.id), json=say(10), headers=me)
    (row,) = await rows(maker)
    async with maker() as session:
        part = await session.get(Participation, row.participation_id)
    assert (row.club_id, part.club_id, part.reading_id) == (club.id, club.id, joined.id)


@pytest.mark.parametrize("setup", ["unknown", "not_joined", "closed"])
async def test_our_refusals_carry_a_string_detail(api, me, maker, club, reading, setup):
    """The contract declares `{detail: str}` for 404 and 409; the 422 of validation has a list."""
    if setup == "unknown":
        target, expected = reading.id + 1000, 404
    elif setup == "not_joined":
        target, expected = reading.id, 409
    else:
        await join(maker, club.id, reading.id, await my_member_id(maker))
        async with maker() as session:
            (await session.get(Reading, reading.id)).status = "finished"
            await session.commit()
        target, expected = reading.id, 409
    refused = await api.post(url(target), json=say(10), headers=me)
    assert refused.status_code == expected
    assert isinstance(refused.json()["detail"], str)
    assert await rows(maker) == []


# --- access -------------------------------------------------------------------------------------


async def test_no_token_is_refused(api, reading):
    assert (await api.post(url(reading.id), json=say(10))).status_code == 401


async def test_a_member_who_left_the_group_cannot_record(api, me, maker, club, joined, bot_session):
    assert (await api.post(url(joined.id), json=say(10), headers=me)).status_code == 201  # premise
    from server.auth import membership

    bot_session.chat_member("left", chat_id=club.tg_chat_id, user_id=ME)
    membership.clear_cache()
    assert (await api.post(url(joined.id), json=say(20), headers=me)).status_code == 403
    assert len(await rows(maker)) == 1


async def test_recording_asks_telegram_only_about_the_caller(api, me, joined, bot_session):
    await api.post(url(joined.id), json=say(10), headers=me)
    assert bot_session.get_chat_member_calls == 1


# --- the log and its current position ----------------------------------------------------------


async def test_two_entries_in_one_transaction_the_later_one_is_current(maker, club, me, joined):
    """Rows written in one transaction share `created_at` (Postgres `now()` is the start of the
    transaction): the later insert has to win on `id`, in the order written."""
    async with maker() as session:
        member = await session.get(Member, await my_member_id(maker))
        await record_progress(session, member, joined.id, Decimal(214), "page")
        await record_progress(session, member, joined.id, Decimal(24), "page")
        await session.commit()
    first, second = await rows(maker)
    assert first.created_at == second.created_at  # the premise: only the id can tell them apart
    async with maker() as session:
        positions = await current_positions_by_reading(session, club.id, [joined.id])
    assert positions[joined.id][await my_member_id(maker)] == second.pct == Decimal("5.56")


async def test_the_new_row_outranks_an_older_one(api, me, maker, joined):
    async with maker() as session:
        part_id = await session.scalar(select(Participation.id).where(Participation.reading_id == joined.id))
        session.add(
            Progress(club_id=joined.club_id, participation_id=part_id, pct=Decimal(90),
                     raw_value=Decimal(90), raw_unit="percent",
                     created_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
        )
        await session.commit()
    await api.post(url(joined.id), json=say(24), headers=me)
    async with maker() as session:
        positions = await current_positions_by_reading(session, joined.club_id, [joined.id])
    assert positions[joined.id][await my_member_id(maker)] == Decimal("5.56")


async def test_the_query_functions_signal_their_refusals_distinctly(maker, club, me, reading):
    async with maker() as session:
        member = await session.get(Member, await my_member_id(maker))
        with pytest.raises(NotJoined):
            await record_progress(session, member, reading.id, Decimal(1), "page")
        with pytest.raises(ReadingNotFound):
            await record_progress(session, member, reading.id + 1000, Decimal(1), "page")
    await join(maker, club.id, reading.id, member.id)
    async with maker() as session:
        member = await session.get(Member, member.id)
        (await session.get(Reading, reading.id)).status = "finished"
        with pytest.raises(ReadingClosed):
            await record_progress(session, member, reading.id, Decimal(1), "page")


# --- the range constraints ---------------------------------------------------------------------


@pytest.mark.parametrize("pct, ok", [("0", True), ("100", True), ("100.01", False), ("-0.01", False)])
async def test_the_database_holds_positions_to_0_through_100(maker, joined, pct, ok):
    """`progress_pct_range` and `notes_pct_range` (never exercised before): the rule that backs
    the clamp in `to_pct` and the spoiler comparison of notes."""
    async with maker() as session:
        part_id = await session.scalar(select(Participation.id).where(Participation.reading_id == joined.id))
        session.add(
            Progress(club_id=joined.club_id, participation_id=part_id, pct=Decimal(pct),
                     raw_value=Decimal(pct), raw_unit="percent")
        )
        if ok:
            await session.commit()
        else:
            with pytest.raises(IntegrityError, match="progress_pct_range"):
                await session.commit()
    async with maker() as session:
        part_id = await session.scalar(select(Participation.id).where(Participation.reading_id == joined.id))
        session.add(Note(club_id=joined.club_id, participation_id=part_id, pct=Decimal(pct), body="x"))
        if ok:
            await session.commit()
        else:
            with pytest.raises(IntegrityError, match="notes_pct_range"):
                await session.commit()
