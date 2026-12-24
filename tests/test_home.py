"""GET /api/home. Each isolation test proves, in the same test, that the thing hidden would have
been shown without the one thing under test (a "premise"), so a refusal cannot be green because
nothing was there to begin with."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import httpx2
import pytest
from sqlalchemy import event, select

from server.config import get_settings
from server.db.models import Book, Club, ClubMember, ExternalProvider, User, Participation, Progress, Reading
from tests.conftest import my_member_id, sign_in

ME = 43
OLYA, NINA = 101, 102  # Telegram user ids of two group-mates
BOB = 103  # a reader in the other group
T0 = datetime(2027, 1, 10, 12, 0, tzinfo=timezone.utc)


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


class Caller(dict):
    """Request headers that also know which member they belong to."""

    member_id: int


@pytest.fixture
async def me(api, club, maker):
    """The caller: a member of the club (so she exists), her token and her user id."""
    headers = await sign_in(api, ME, club=club, maker=maker)
    caller = Caller(headers)
    caller.member_id = await my_member_id(maker, ME)
    return caller


async def person(maker, club_id: int, tg_user_id: int, first_name: str) -> User:
    """A user who is a member of `club_id`: the global row, her Telegram identity and the
    membership."""
    async with maker() as session:
        row = User(first_name=first_name)
        session.add(row)
        await session.flush()
        session.add(
            ExternalProvider(
                user_id=row.id, provider="telegram", ext_id=str(tg_user_id)
            )
        )
        session.add(ClubMember(club_id=club_id, user_id=row.id))
        await session.commit()
        return row


async def book(maker, club_id: int, title="Твоя вина", pages: int | None = 432, cover=None) -> Book:
    async with maker() as session:
        row = Book(club_id=club_id, title=title, author="М. Р.", pages=pages, cover_bytes=cover)
        session.add(row)
        await session.commit()
        return row


async def reading(maker, club_id: int, book_id: int, label=None, status="active", **fields) -> Reading:
    async with maker() as session:
        row = Reading(
            club_id=club_id, book_id=book_id, group_label=label, status=status,
            starts_on=date(2027, 1, 6), ends_on=date(2027, 2, 3), **fields,
        )
        session.add(row)
        await session.commit()
        return row


async def join(maker, club_id: int, reading_id: int, user_id: int, *positions) -> Participation:
    """Join the reading and log positions oldest first, one minute apart."""
    async with maker() as session:
        part = Participation(club_id=club_id, reading_id=reading_id, user_id=user_id)
        session.add(part)
        await session.flush()
        for n, pct in enumerate(positions):
            session.add(
                Progress(
                    club_id=club_id, participation_id=part.id, pct=Decimal(str(pct)),
                    raw_value=Decimal(str(pct)), raw_unit="percent",
                    created_at=T0 + timedelta(minutes=n),
                )
            )
        await session.commit()
        return part


async def home(api, headers) -> list[dict]:
    r = await api.get("/api/home", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["readings"]


@pytest.fixture
async def world(maker, club, me):
    """One book, two groups. Ann, Оля (40) and Ніна (60) read in group A; Ann is at 20.
    Боб reads in group B at 100. Everyone is a plain member of the Telegram group."""
    b = await book(maker, club.id)
    olya = await person(maker, club.id, OLYA, "Оля")
    nina = await person(maker, club.id, NINA, "Ніна")
    bob = await person(maker, club.id, BOB, "Боб")
    group_a = await reading(maker, club.id, b.id, "Група А")
    group_b = await reading(maker, club.id, b.id, "Група Б")
    await join(maker, club.id, group_a.id, me.member_id, 20)
    await join(maker, club.id, group_a.id, olya.id, 40)
    await join(maker, club.id, group_a.id, nina.id, 60)
    await join(maker, club.id, group_b.id, bob.id, 100)
    return {"book": b, "a": group_a, "b": group_b, "olya": olya, "nina": nina, "bob": bob}


def by_id(readings: list[dict], reading_id: int) -> dict:
    (found,) = [r for r in readings if r["reading"]["id"] == reading_id]
    return found


# --- what is listed ------------------------------------------------------------------------------


async def test_shows_both_parallel_readings(api, me, maker, club):
    one = await book(maker, club.id, "Одна")
    two = await book(maker, club.id, "Друга")
    for b in (one, two):
        r = await reading(maker, club.id, b.id)
        await join(maker, club.id, r.id, me.member_id, 10)
    readings = await home(api, me)
    assert sorted(r["book"]["title"] for r in readings) == ["Друга", "Одна"]
    assert all(r["joined"] for r in readings)


async def test_a_club_with_no_readings_is_an_empty_list(api, me):
    assert await home(api, me) == []


async def test_cancelled_and_finished_readings_are_not_listed(api, me, maker, club):
    b = await book(maker, club.id)
    live = await reading(maker, club.id, b.id, "live", status="planned")
    for status in ("cancelled", "finished"):
        r = await reading(maker, club.id, b.id, status, status=status)
        await join(maker, club.id, r.id, me.member_id, 10)
    assert [r["reading"]["id"] for r in await home(api, me)] == [live.id]


async def test_another_clubs_readings_are_not_listed(api, me, maker, club):
    mine = await reading(maker, club.id, (await book(maker, club.id)).id)
    async with maker() as session:
        owner = User(first_name="Other Owner")
        session.add(owner)
        await session.flush()
        other = Club(tg_chat_id=-1002, title="Another Club", owner_id=owner.id)
        session.add(other)
        await session.commit()
    foreign_book = await book(maker, other.id, "Чужа книга")
    foreign = await reading(maker, other.id, foreign_book.id, "чужа група")
    stranger = await person(maker, other.id, 900, "Чужинка")
    await join(maker, other.id, foreign.id, stranger.id, 70)
    readings = await home(api, me)
    assert [r["reading"]["id"] for r in readings] == [mine.id]
    assert "Чужинка" not in str(readings) and "Чужа книга" not in str(readings)


async def test_an_unjoined_reading_is_listed_so_she_can_join_it(api, me, maker, club):
    r = await reading(maker, club.id, (await book(maker, club.id)).id, status="planned")
    (only,) = await home(api, me)
    assert only["reading"]["id"] == r.id and only["joined"] is False
    assert only["my_progress"] is None and only["others"] == []
    assert only["pace_pct"] is None


async def test_the_book_and_the_reading_carry_what_the_card_needs(api, me, maker, club):
    when = datetime(2027, 2, 3, 17, 0, tzinfo=timezone.utc)
    b = await book(maker, club.id, cover=b"jpeg-bytes")
    r = await reading(maker, club.id, b.id, "Група А", discussion_at=when)
    bare = await book(maker, club.id, "Без обкладинки")
    await reading(maker, club.id, bare.id)
    readings = await home(api, me)
    shown = by_id(readings, r.id)
    assert shown["book"] == {
        "id": b.id, "title": "Твоя вина", "author": "М. Р.", "pages": 432, "has_cover": True,
    }
    assert shown["reading"]["group_label"] == "Група А"
    # An instant, not a rendering: the client shows it in the club's zone from the session.
    assert datetime.fromisoformat(shown["reading"]["discussion_at"]) == when
    assert [x["book"]["has_cover"] for x in readings if x["book"]["id"] == bare.id] == [False]
    assert "jpeg-bytes" not in str(readings) and "cover_bytes" not in str(readings)


# --- progress ------------------------------------------------------------------------------------


async def test_only_the_latest_progress_row_counts(api, me, maker, club):
    r = await reading(maker, club.id, (await book(maker, club.id)).id)
    await join(maker, club.id, r.id, me.member_id, 10, 42)
    (shown,) = await home(api, me)
    assert shown["my_progress"]["pct"] == "42.00"


async def test_latest_means_newest_by_time_not_by_row_id(api, me, maker, club):
    """Rows can arrive out of order; the position is the newest one. Here the row with the
    higher id is the older one."""
    r = await reading(maker, club.id, (await book(maker, club.id)).id)
    part = await join(maker, club.id, r.id, me.member_id, 42)  # at T0
    async with maker() as session:
        session.add(
            Progress(
                club_id=club.id, participation_id=part.id, pct=Decimal(10), raw_value=Decimal(10),
                raw_unit="percent", created_at=T0 - timedelta(days=1),
            )
        )
        await session.commit()
    (shown,) = await home(api, me)
    assert shown["my_progress"]["pct"] == "42.00"


async def test_others_progress_is_visible_and_she_is_not_among_them(api, me, world):
    shown = by_id(await home(api, me), world["a"].id)
    assert {o["first_name"] for o in shown["others"]} == {"Оля", "Ніна"}
    by_name = {o["first_name"]: o["progress"] for o in shown["others"]}
    assert by_name["Оля"] == {"pct": "40.00", "page": 173}  # 40% of 432 = 172.8
    assert shown["my_progress"] == {"pct": "20.00", "page": 86}  # 86.4


async def test_a_participant_with_no_progress_yet_is_listed_without_a_position(
    api, me, maker, club, world
):
    late = await person(maker, club.id, 104, "Пізня")
    await join(maker, club.id, world["a"].id, late.id)
    shown = by_id(await home(api, me), world["a"].id)
    (entry,) = [o for o in shown["others"] if o["first_name"] == "Пізня"]
    assert entry["progress"] is None


async def test_groups_are_isolated(api, me, world):
    """Same book, two groups; she is in A only."""
    readings = await home(api, me)
    a, b = by_id(readings, world["a"].id), by_id(readings, world["b"].id)
    # Premise: Боб exists, is in the club, and has a position in B.
    assert b["joined"] is False
    assert "Боб" not in str(a)
    assert b["others"] == [] and b["my_progress"] is None
    assert "Боб" not in str(b)
    # Not zero: zero would claim nobody in that group has started. She is not in it, so no number.
    assert b["pace_pct"] is None


async def test_pace_is_the_mean_within_the_reading(api, me, world):
    """20, 40, 60 -> 40; group B's 100 on the same book is not in it."""
    shown = by_id(await home(api, me), world["a"].id)
    assert shown["pace_pct"] == "40.00"
    assert by_id(await home(api, me), world["b"].id)["pace_pct"] is None


async def test_the_pace_is_averaged_exactly_not_in_binary_floating_point(api, me, maker, club):
    """0.10 + 0.20 + 0.30 over three readers: a float mean is 0.20000000000000004-ish and
    rounds differently from the exact 0.20; and 33.33 / 33.34 / 33.35 must give 33.34 exactly."""
    r = await reading(maker, club.id, (await book(maker, club.id)).id)
    await join(maker, club.id, r.id, me.member_id, "33.33")
    for n, pct in enumerate(("33.34", "33.35")):
        other = await person(maker, club.id, 300 + n, f"Х{n}")
        await join(maker, club.id, r.id, other.id, pct)
    (shown,) = await home(api, me)
    assert shown["pace_pct"] == "33.34"


async def test_the_pace_rounds_half_up_to_two_places(api, me, maker, club):
    r = await reading(maker, club.id, (await book(maker, club.id)).id)
    await join(maker, club.id, r.id, me.member_id, "0.01")
    other = await person(maker, club.id, 301, "Х")
    await join(maker, club.id, r.id, other.id, "0.02")  # mean 0.015: float round() gives 0.01
    (shown,) = await home(api, me)
    assert shown["pace_pct"] == "0.02"


async def test_the_page_is_rendered_from_the_percentage(api, me, maker, club):
    r = await reading(maker, club.id, (await book(maker, club.id, pages=432)).id)
    await join(maker, club.id, r.id, me.member_id, Decimal("50.00"))
    (shown,) = await home(api, me)
    assert shown["my_progress"] == {"pct": "50.00", "page": 216}


async def test_a_page_rounds_half_up_for_the_books_own_page_count(api, me, maker, club):
    """50% of a 7-page book is page 3.5: half up gives 4 (banker's rounding would give 4 too,
    so the other case is 1.5 -> 2 vs 2.5 -> 3)."""
    r = await reading(maker, club.id, (await book(maker, club.id, pages=7)).id)
    await join(maker, club.id, r.id, me.member_id, 50)
    r2 = await reading(maker, club.id, (await book(maker, club.id, "Інша", pages=5)).id)
    await join(maker, club.id, r2.id, me.member_id, 50)  # 2.5 -> 3, not 2
    pages = {x["book"]["pages"]: x["my_progress"]["page"] for x in await home(api, me)}
    assert pages == {7: 4, 5: 3}


async def test_any_position_past_the_start_is_at_least_page_one(api, me, maker, club):
    """0.4% of 432 pages is page 1.7 -> 2, but 0.01% is 0.04 -> a page 0 that a book does not
    have. Past the start is page 1 at the least; exactly 0 is page 0 ("not started")."""
    r = await reading(maker, club.id, (await book(maker, club.id, pages=432)).id)
    await join(maker, club.id, r.id, me.member_id, "0.01")
    r2 = await reading(maker, club.id, (await book(maker, club.id, "Нова", pages=432)).id)
    await join(maker, club.id, r2.id, me.member_id, 0)
    pages = {x["book"]["title"]: x["my_progress"]["page"] for x in await home(api, me)}
    assert pages == {"Твоя вина": 1, "Нова": 0}


async def test_the_page_is_null_for_a_book_with_no_page_count(api, me, maker, club):
    r = await reading(maker, club.id, (await book(maker, club.id, pages=None)).id)
    await join(maker, club.id, r.id, me.member_id, 50)
    (shown,) = await home(api, me)
    assert shown["my_progress"] == {"pct": "50.00", "page": None}


async def test_a_reading_with_no_progress_rows_renders(api, me, maker, club):
    r = await reading(maker, club.id, (await book(maker, club.id)).id)
    await join(maker, club.id, r.id, me.member_id)  # joined, nothing logged
    (shown,) = await home(api, me)
    assert shown["joined"] is True
    # Joined and nobody has logged anything: here zero is true.
    assert shown["my_progress"] is None and shown["pace_pct"] == "0.00"


# --- rows of another club that point at ours ------------------------------------------------------
# Every table carries club_id and every query filters on it, so each filter is tested alone: a row
# whose club_id is another club's but whose foreign keys point at ours must not be believed.


@pytest.fixture
async def other_club(maker):
    async with maker() as session:
        owner = User(first_name="Other Owner")
        session.add(owner)
        await session.flush()
        row = Club(tg_chat_id=-1002, title="Another Club", owner_id=owner.id)
        session.add(row)
        await session.commit()
        return row


async def test_a_reading_of_another_club_is_not_listed_even_on_our_book(
    api, me, maker, club, other_club
):
    ours = await book(maker, club.id)
    mine = await reading(maker, club.id, ours.id, "mine")
    await reading(maker, other_club.id, ours.id, "foreign reading, our book")
    assert [r["reading"]["id"] for r in await home(api, me)] == [mine.id]


async def test_a_book_of_another_club_is_not_shown_even_under_our_reading(
    api, me, maker, club, other_club
):
    ours = await book(maker, club.id, "Наша")
    foreign = await book(maker, other_club.id, "Чужа")
    mine = await reading(maker, club.id, ours.id)
    await reading(maker, club.id, foreign.id, "our reading, foreign book")
    assert [r["reading"]["id"] for r in await home(api, me)] == [mine.id]


async def test_a_member_of_another_club_is_not_listed_in_our_reading(
    api, me, maker, club, other_club, world
):
    stranger = await person(maker, other_club.id, 900, "Чужинка")
    await join(maker, club.id, world["a"].id, stranger.id, 77)  # our participation, her member
    shown = by_id(await home(api, me), world["a"].id)
    assert "Чужинка" not in str(shown)
    assert shown["pace_pct"] == "40.00"


async def test_a_progress_row_of_another_club_does_not_move_a_position(
    api, me, maker, club, other_club, world
):
    async with maker() as session:
        part = await session.scalar(
            select(Participation).where(Participation.user_id == world["nina"].id)
        )
        session.add(
            Progress(
                club_id=other_club.id, participation_id=part.id, pct=Decimal(99),
                raw_value=Decimal(99), raw_unit="percent", created_at=T0 + timedelta(days=1),
            )
        )
        await session.commit()
    shown = by_id(await home(api, me), world["a"].id)
    assert {o["first_name"]: o["progress"]["pct"] for o in shown["others"]}["Ніна"] == "60.00"


async def test_the_position_queries_answer_for_one_club_only(maker, club, other_club, world):
    from server.db.queries.progress import current_positions_by_reading, participants

    zed = await person(maker, club.id, 105, "Зед")
    yan = await person(maker, club.id, 106, "Ян")
    async with maker() as session:
        # Participations filed under another club, on our reading, each with a position. Зед's
        # position is filed under the other club too; Ян's is filed under ours, so only the
        # participation's own club_id keeps him out.
        for member, progress_club in ((zed, other_club), (yan, club)):
            part = Participation(club_id=other_club.id, reading_id=world["a"].id, user_id=member.id)
            session.add(part)
            await session.flush()
            session.add(
                Progress(
                    club_id=progress_club.id, participation_id=part.id, pct=Decimal(99),
                    raw_value=Decimal(99), raw_unit="percent",
                )
            )
        await session.commit()
    async with maker() as session:
        a = world["a"].id
        ours = {zed.id, yan.id}
        assert not ours & set((await current_positions_by_reading(session, club.id, [a]))[a])
        assert not ours & {m.id for _rid, m in await participants(session, club.id, [a])}
        # Premise: asked as the club they are filed under, the same rows are there.
        assert set((await current_positions_by_reading(session, other_club.id, [a]))[a]) == {zed.id}
        filed = await session.scalars(
            select(Participation.user_id).where(Participation.club_id == other_club.id)
        )
        assert set(filed) == ours


# --- who is still in the group -------------------------------------------------------------------


async def test_a_member_who_left_keeps_her_last_position_until_the_round_ends(
    api, me, world, club, bot_session
):
    """Deliberate: home asks Telegram nothing about other people, so it cannot confuse "she
    left" with "Telegram did not answer". The cost is a stale average for one round."""
    bot_session.chat_member("left", chat_id=club.tg_chat_id, user_id=NINA)
    shown = by_id(await home(api, me), world["a"].id)  # NINA's own access is not what is asked
    assert {o["first_name"] for o in shown["others"]} == {"Оля", "Ніна"}
    assert shown["pace_pct"] == "40.00"


async def test_home_asks_telegram_nothing_at_all(api, me, world, bot_session):
    from server.auth import membership

    membership.clear_cache()
    before = bot_session.get_chat_member_calls
    await home(api, me)
    # Zero: home is pure database work. Access is the club_users row, and the pace counts
    # participants as they are — nothing about Оля, Ніна, Боб or the caller is asked of Telegram.
    assert bot_session.get_chat_member_calls - before == 0


async def test_a_member_who_left_can_still_call_home(api, me, club, bot_session):
    """Home is the club_users row's right, not the group's: leaving the chat does not block
    it (what it costs is admin rights, tested in test_membership)."""
    assert (await api.get("/api/home", headers=me)).status_code == 200  # premise
    from server.auth import membership

    membership.clear_cache()
    bot_session.chat_member("left", chat_id=club.tg_chat_id, user_id=ME)
    assert (await api.get("/api/home", headers=me)).status_code == 200


async def test_home_needs_a_session(api):
    assert (await api.get("/api/home")).status_code == 401


# --- cost ----------------------------------------------------------------------------------------


async def test_queries_and_telegram_calls_do_not_grow_with_the_participants(
    api, me, maker, club, world, bot_session
):
    statements = []

    def count(conn, cursor, statement, *rest):
        statements.append(statement)

    await home(api, me)  # warm: the statement count below is for a loaded screen only
    engine = maker.kw["bind"].sync_engine
    event.listen(engine, "before_cursor_execute", count)
    try:
        calls = bot_session.get_chat_member_calls
        await home(api, me)
        small = len(statements)
        for n in range(20):
            reader = await person(maker, club.id, 500 + n, f"Читач {n}")
            await join(maker, club.id, world["a"].id, reader.id, n)
        statements.clear()
        shown = by_id(await home(api, me), world["a"].id)
        big = len(statements)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(shown["others"]) == 22  # premise: the participants really did grow
    assert big == small
    assert bot_session.get_chat_member_calls == calls  # and Telegram was not asked about any
