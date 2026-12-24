"""Finishing a book: POST /api/readings/{id}/finish.

Finishing is the member's own act on her own participation (`finished_at`, `rating` live on the
participation row): the club's rounds are closed by the admin, a book is closed by whoever read it.
Every refusal test proves its premise in the same test (the same caller succeeds once the one
condition under test is met), so a refusal cannot be green because of an earlier check.
"""

from decimal import Decimal

import httpx2
import pytest
from sqlalchemy import select

from server.auth.tokens import issue_token
from server.config import get_settings
from server.db.models import Club, ClubMember, ExternalProvider, User, Participation, Progress, Reading
from tests.conftest import (
    ME,
    OLYA,
    club_headers,
    join,
    make_book,
    make_reading,
    my_member_id,
    rows,
    sign_in,
)

# --- fixtures (the app wiring is the one test_progress uses) ------------------------------------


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


@pytest.fixture
async def me(api, club, maker):
    return await sign_in(api, ME, club=club, maker=maker)


@pytest.fixture
async def other_club(maker):
    async with maker() as session:
        owner = User(first_name="Other Owner")
        session.add(owner)
        await session.flush()
        row = Club(tg_chat_id=-1002, title="Another Club", locale="en", owner_id=owner.id)
        session.add(row)
        await session.commit()
        return row


@pytest.fixture
async def reading(maker, club):
    return await make_reading(maker, club.id, (await make_book(maker, club.id)).id)


@pytest.fixture
async def joined(maker, club, me, reading) -> Reading:
    """The caller has joined `reading`."""
    await join(maker, club.id, reading.id, await my_member_id(maker))
    return reading


def url(reading_id: int) -> str:
    return f"/api/readings/{reading_id}/finish"


def progress_url(reading_id: int) -> str:
    return f"/api/readings/{reading_id}/progress"


async def mine(maker, reading_id: int) -> Participation:
    async with maker() as session:
        return await session.scalar(
            select(Participation).where(
                Participation.reading_id == reading_id,
                Participation.user_id == await my_member_id(maker),
            )
        )


async def set_status(maker, reading_id: int, status: str) -> None:
    async with maker() as session:
        (await session.get(Reading, reading_id)).status = status
        await session.commit()


# --- finishing ----------------------------------------------------------------------------------


async def test_finishing_sets_the_timestamp_and_the_rating(api, me, maker, joined):
    assert (await mine(maker, joined.id)).finished_at is None  # premise
    r = await api.post(url(joined.id), json={"rating": 5}, headers=me)
    assert r.status_code == 200, r.text
    row = await mine(maker, joined.id)
    assert row.finished_at is not None and row.rating == 5
    body = r.json()
    assert (body["id"], body["reading_id"], body["rating"]) == (row.id, joined.id, 5)
    assert body["finished_at"] is not None


@pytest.mark.parametrize("body", [{"rating": None}, {}])
async def test_a_rating_is_optional(api, me, maker, joined, body):
    r = await api.post(url(joined.id), json=body, headers=me)
    assert r.status_code == 200, r.text
    row = await mine(maker, joined.id)
    assert row.finished_at is not None and row.rating is None
    assert r.json()["rating"] is None


@pytest.mark.parametrize("rating", [1, 5])
async def test_the_ends_of_the_scale_are_accepted(api, me, maker, joined, rating):
    assert (await api.post(url(joined.id), json={"rating": rating}, headers=me)).status_code == 200
    assert (await mine(maker, joined.id)).rating == rating


@pytest.mark.parametrize("rating", [0, 6, -1, 2.5, "5", True])
async def test_a_rating_outside_one_to_five_is_rejected(api, me, maker, joined, rating):
    refused = await api.post(url(joined.id), json={"rating": rating}, headers=me)
    assert refused.status_code == 422
    assert isinstance(refused.json()["detail"], list)  # request validation, not our own refusal
    row = await mine(maker, joined.id)
    assert row.finished_at is None and row.rating is None
    assert await rows(maker) == []
    # Premise: the same caller on the same reading finishes with a valid rating.
    assert (await api.post(url(joined.id), json={"rating": 4}, headers=me)).status_code == 200


async def test_finishing_records_a_hundred_percent(api, me, maker, club, joined):
    await api.post(progress_url(joined.id), json={"value": 100, "unit": "page"}, headers=me)
    await api.post(url(joined.id), json={"rating": 4}, headers=me)
    first, last = await rows(maker)
    assert first.pct == Decimal("23.15")
    assert (last.pct, last.raw_value, last.raw_unit) == (Decimal("100.00"), Decimal(100), "percent")
    assert (last.club_id, last.participation_id) == (club.id, first.participation_id)
    assert last.pct.as_tuple().exponent == -2  # a Decimal, two places, like every position


async def test_the_position_and_the_finish_agree_on_home(api, me, joined):
    await api.post(progress_url(joined.id), json={"value": 100, "unit": "page"}, headers=me)
    await api.post(url(joined.id), json={"rating": 4}, headers=me)
    (shown,) = (await api.get("/api/home", headers=me)).json()["readings"]
    assert shown["my_progress"] == {"pct": "100.00", "page": 432}
    assert shown["pace_pct"] == "100.00"


async def test_finishing_without_logging_anything_first_still_records_the_end(api, me, maker, joined):
    assert await rows(maker) == []  # premise: she never logged a position
    assert (await api.post(url(joined.id), json={"rating": None}, headers=me)).status_code == 200
    (only,) = await rows(maker)
    assert only.pct == Decimal("100.00")


async def test_finishing_twice_updates_the_rating_rather_than_failing(api, me, maker, joined):
    first = await api.post(url(joined.id), json={"rating": 3}, headers=me)
    stamp = (await mine(maker, joined.id)).finished_at
    again = await api.post(url(joined.id), json={"rating": 5}, headers=me)
    assert (first.status_code, again.status_code) == (200, 200)
    row = await mine(maker, joined.id)
    assert row.rating == 5
    assert row.finished_at == stamp  # the day she finished does not move
    assert len(await rows(maker)) == 1  # and the end is not recorded twice
    assert again.json()["id"] == first.json()["id"]


async def test_finishing_again_without_a_rating_keeps_the_one_she_gave(api, me, maker, joined):
    await api.post(url(joined.id), json={"rating": 4}, headers=me)
    assert (await api.post(url(joined.id), json={"rating": None}, headers=me)).status_code == 200
    assert (await mine(maker, joined.id)).rating == 4


async def test_finishing_touches_only_her_own_participation(api, me, maker, club, reading):
    async with maker() as session:
        olya = User(first_name="Оля")
        session.add(olya)
        await session.flush()
        session.add(
            ExternalProvider(
                user_id=olya.id, provider="telegram", ext_id=str(OLYA)
            )
        )
        session.add(ClubMember(club_id=club.id, user_id=olya.id))
        await session.commit()
    # Оля's participation is the older row, so a lookup that forgot whose it is would pick hers.
    await join(maker, club.id, reading.id, olya.id)
    await join(maker, club.id, reading.id, await my_member_id(maker))
    assert (await api.post(url(reading.id), json={"rating": 5}, headers=me)).status_code == 200
    async with maker() as session:
        hers = await session.scalar(select(Participation).where(Participation.user_id == olya.id))
        assert (hers.finished_at, hers.rating) == (None, None)
        (final,) = (await session.scalars(select(Progress))).all()
        assert final.participation_id == (await mine(maker, reading.id)).id
    assert (await mine(maker, reading.id)).rating == 5
    # Premise: the book was still open for her, and finishing it is hers to do with her own token.
    olya_headers = club_headers(issue_token(get_settings(), olya.id), club.id)
    assert (await api.post(url(reading.id), json={"rating": 2}, headers=olya_headers)).status_code == 200


async def test_a_planned_reading_can_be_finished_early(api, me, maker, club):
    ahead = await make_reading(maker, club.id, (await make_book(maker, club.id)).id, status="planned")
    await join(maker, club.id, ahead.id, await my_member_id(maker))
    assert (await api.post(url(ahead.id), json={"rating": 2}, headers=me)).status_code == 200


async def test_finishing_does_not_change_the_reading_itself(api, me, maker, joined):
    assert (await api.post(url(joined.id), json={"rating": 5}, headers=me)).status_code == 200
    assert (await mine(maker, joined.id)).finished_at is not None  # she finished...
    async with maker() as session:
        assert (await session.get(Reading, joined.id)).status == "active"  # ...the round did not


# --- she has to have joined, and the round has to be open --------------------------------------


async def test_finishing_requires_having_joined(api, me, maker, club, reading):
    refused = await api.post(url(reading.id), json={"rating": 5}, headers=me)
    assert refused.status_code == 409
    assert await rows(maker) == []
    assert (await api.post(f"/api/readings/{reading.id}/join", headers=me)).status_code == 201
    assert (await api.post(url(reading.id), json={"rating": 5}, headers=me)).status_code == 200


async def test_joining_another_reading_does_not_open_this_one(api, me, maker, club, reading):
    other = await make_reading(maker, club.id, (await make_book(maker, club.id, title="Інша")).id)
    await join(maker, club.id, other.id, await my_member_id(maker))
    assert (await api.post(url(other.id), json={}, headers=me)).status_code == 200  # premise
    assert (await api.post(url(reading.id), json={}, headers=me)).status_code == 409


async def test_a_cancelled_round_cannot_be_finished_into(api, me, maker, joined):
    await set_status(maker, joined.id, "cancelled")
    refused = await api.post(url(joined.id), json={"rating": 5}, headers=me)
    assert refused.status_code == 409
    assert "cancelled" in refused.json()["detail"]
    row = await mine(maker, joined.id)
    assert (row.finished_at, row.rating) == (None, None)
    assert await rows(maker) == []
    # Premise: the same participation, in a round that is open again, finishes.
    await set_status(maker, joined.id, "active")
    assert (await api.post(url(joined.id), json={"rating": 5}, headers=me)).status_code == 200


async def test_a_closed_round_can_still_be_finished_and_rated(api, me, maker, joined):
    """The club reads, discusses, then the admin closes the round; people rate after the talk."""
    await set_status(maker, joined.id, "finished")
    r = await api.post(url(joined.id), json={"rating": 4}, headers=me)
    assert r.status_code == 200, r.text
    row = await mine(maker, joined.id)
    assert (row.rating, row.finished_at is not None) == (4, True)
    assert len(await rows(maker)) == 1


async def test_a_rating_can_be_changed_after_the_round_closes(api, me, maker, joined):
    assert (await api.post(url(joined.id), json={"rating": 3}, headers=me)).status_code == 200
    await set_status(maker, joined.id, "finished")
    assert (await api.post(url(joined.id), json={"rating": 5}, headers=me)).status_code == 200
    assert (await mine(maker, joined.id)).rating == 5


async def test_a_closed_round_still_takes_no_progress(api, me, maker, joined):
    """Finishing's wider rule does not leak into recording."""
    assert (await api.post(progress_url(joined.id), json={"value": 10, "unit": "page"}, headers=me)).status_code == 201
    await set_status(maker, joined.id, "finished")
    assert (await api.post(progress_url(joined.id), json={"value": 20, "unit": "page"}, headers=me)).status_code == 409
    assert (await api.post(url(joined.id), json={}, headers=me)).status_code == 200


async def test_finishing_again_puts_a_position_that_slipped_back_to_a_hundred(api, me, maker, joined):
    assert (await api.post(url(joined.id), json={"rating": 5}, headers=me)).status_code == 200
    stamp = (await mine(maker, joined.id)).finished_at
    assert (await api.post(progress_url(joined.id), json={"value": 200, "unit": "page"}, headers=me)).status_code == 201
    (shown,) = (await api.get("/api/home", headers=me)).json()["readings"]
    assert shown["my_progress"]["pct"] == "46.30"  # premise: the slip is what home publishes

    assert (await api.post(url(joined.id), json={"rating": 5}, headers=me)).status_code == 200
    (shown,) = (await api.get("/api/home", headers=me)).json()["readings"]
    assert shown["my_progress"] == {"pct": "100.00", "page": 432}
    assert shown["pace_pct"] == "100.00"
    assert (await mine(maker, joined.id)).finished_at == stamp  # the day she finished stays
    assert len(await rows(maker)) == 3


async def test_finishing_again_at_a_hundred_writes_no_row(api, me, maker, joined):
    for _ in range(3):
        assert (await api.post(url(joined.id), json={}, headers=me)).status_code == 200
    assert len(await rows(maker)) == 1


async def test_a_position_row_of_another_club_is_not_her_position(api, me, maker, club, other_club, joined):
    """A row on her participation but stamped with another club: not hers to count as 'at 100'."""
    part = await mine(maker, joined.id)
    async with maker() as session:
        session.add(
            Progress(
                club_id=other_club.id, participation_id=part.id,
                pct=Decimal("100.00"), raw_value=Decimal(100), raw_unit="percent",
            )
        )
        await session.commit()
    assert (await api.post(url(joined.id), json={}, headers=me)).status_code == 200
    ours = [r for r in await rows(maker) if r.club_id == club.id]
    assert len(ours) == 1 and ours[0].pct == Decimal("100.00")
    # Premise: with a row of her own club at 100, a second finish writes nothing more.
    assert (await api.post(url(joined.id), json={}, headers=me)).status_code == 200
    assert len([r for r in await rows(maker) if r.club_id == club.id]) == 1


async def test_a_stale_copy_of_the_participation_does_not_move_the_finish(maker, club, me, joined):
    from server.db.queries.progress import finish_participation

    async with maker() as stale, maker() as other:
        member = await stale.get(User, await my_member_id(maker))
        old = await stale.scalar(select(Participation))  # in the identity map, finished_at None
        assert old.finished_at is None
        await finish_participation(other, await other.get(User, member.id), club.id, joined.id, 3)
        await other.commit()
        stamp = (await mine(maker, joined.id)).finished_at
        again = await finish_participation(stale, member, club.id, joined.id, 4)
        await stale.commit()
        assert again.finished_at == stamp


async def test_a_reading_that_does_not_exist_is_not_found(api, me, joined):
    assert (await api.post(url(joined.id), json={}, headers=me)).status_code == 200  # premise
    assert (await api.post(url(joined.id + 1000), json={}, headers=me)).status_code == 404


# --- another club -------------------------------------------------------------------------------


async def test_another_clubs_reading_is_not_found(api, me, maker, club, other_club):
    foreign = await make_reading(maker, other_club.id, (await make_book(maker, other_club.id)).id)
    async with maker() as session:
        zoe = User(first_name="Zoe")
        session.add(zoe)
        await session.flush()
        session.add(
            ExternalProvider(
                user_id=zoe.id, provider="telegram", ext_id="900"
            )
        )
        session.add(ClubMember(club_id=other_club.id, user_id=zoe.id))
        await session.commit()
    await join(maker, other_club.id, foreign.id, zoe.id)
    zoe_headers = club_headers(issue_token(get_settings(), zoe.id), other_club.id)
    assert (await api.post(url(foreign.id), json={"rating": 5}, headers=zoe_headers)).status_code == 200
    before = [r.id for r in await rows(maker)]

    refused = await api.post(url(foreign.id), json={"rating": 1}, headers=me)
    assert refused.status_code == 404
    assert refused.json() == (await api.post(url(foreign.id + 1000), json={}, headers=me)).json()
    assert [r.id for r in await rows(maker)] == before
    async with maker() as session:
        assert (await session.scalar(select(Participation))).rating == 5  # Zoe's, untouched


async def test_a_foreign_reading_she_holds_a_participation_in_is_still_not_found(
    api, me, maker, club, other_club
):
    """The foreign reading is on OUR book and the participation is ours: only the reading's own
    club_id says it is not hers to finish."""
    foreign = await make_reading(maker, other_club.id, (await make_book(maker, club.id)).id)
    await join(maker, club.id, foreign.id, await my_member_id(maker))
    assert (await api.post(url(foreign.id), json={}, headers=me)).status_code == 404
    assert await rows(maker) == []
    async with maker() as session:
        (await session.get(Reading, foreign.id)).club_id = club.id
        await session.commit()
    assert (await api.post(url(foreign.id), json={}, headers=me)).status_code == 200  # premise


async def test_a_book_of_another_club_is_not_found(api, me, maker, club, other_club):
    r = await make_reading(maker, club.id, (await make_book(maker, other_club.id)).id)
    await join(maker, club.id, r.id, await my_member_id(maker))
    assert (await api.post(url(r.id), json={}, headers=me)).status_code == 404
    assert await rows(maker) == []
    async with maker() as session:
        (await session.get(Reading, r.id)).book_id = (await make_book(maker, club.id)).id
        await session.commit()
    assert (await api.post(url(r.id), json={}, headers=me)).status_code == 200  # premise


async def test_a_participation_of_another_club_is_not_hers(api, me, maker, club, other_club, reading):
    await join(maker, other_club.id, reading.id, await my_member_id(maker))
    assert (await api.post(url(reading.id), json={"rating": 5}, headers=me)).status_code == 409
    assert await rows(maker) == []
    async with maker() as session:
        row = await session.scalar(select(Participation))
        assert (row.finished_at, row.rating) == (None, None)
        row.club_id = club.id
        await session.commit()
    assert (await api.post(url(reading.id), json={"rating": 5}, headers=me)).status_code == 200  # premise


async def test_the_final_row_is_stamped_with_the_members_club(api, me, maker, club, joined):
    await api.post(url(joined.id), json={}, headers=me)
    (row,) = await rows(maker)
    assert row.club_id == club.id


@pytest.mark.parametrize("setup", ["unknown", "not_joined", "cancelled"])
async def test_our_refusals_carry_a_string_detail(api, me, maker, club, reading, setup):
    if setup == "unknown":
        await join(maker, club.id, reading.id, await my_member_id(maker))
        assert (await api.post(url(reading.id), json={}, headers=me)).status_code == 200  # premise
        target, expected = reading.id + 1000, 404
    elif setup == "not_joined":
        target, expected = reading.id, 409
    else:
        await join(maker, club.id, reading.id, await my_member_id(maker))
        await set_status(maker, reading.id, "cancelled")
        target, expected = reading.id, 409
    refused = await api.post(url(target), json={}, headers=me)
    assert refused.status_code == expected
    assert isinstance(refused.json()["detail"], str)


# --- access -------------------------------------------------------------------------------------


async def test_no_token_is_refused(api, reading):
    assert (await api.post(url(reading.id), json={})).status_code == 401


async def test_a_member_who_left_the_group_can_still_finish(api, me, maker, club, joined, bot_session):
    """Finishing is the club_members row's right, not the group's: leaving the chat does not
    block it (nothing in the app asks Telegram about members any more)."""
    from server.auth import membership

    bot_session.chat_member("left", chat_id=club.tg_chat_id, user_id=ME)
    membership.clear_cache()
    assert (await api.post(url(joined.id), json={"rating": 5}, headers=me)).status_code == 200
    assert (await mine(maker, joined.id)).finished_at is not None


async def test_finishing_asks_telegram_nothing_at_all(api, me, joined, bot_session):
    # Neither the session open nor finishing asks Telegram anything: access is the membership
    # row, and rights are the stored role.
    assert bot_session.get_chat_member_calls == 0
    assert (await api.post(url(joined.id), json={"rating": 5}, headers=me)).status_code == 200
    assert bot_session.get_chat_member_calls == 0


# --- a double tap -------------------------------------------------------------------------------


async def test_two_finishes_at_once_write_one_final_row(maker, club, me, joined):
    import asyncio

    from server.db.queries.progress import finish_participation

    async def tap(rating):
        async with maker() as session:
            member = await session.get(User, await my_member_id(maker))
            await finish_participation(session, member, club.id, joined.id, rating)
            await asyncio.sleep(0.2)  # hold the transaction open so the other one has to wait
            await session.commit()

    await asyncio.gather(tap(4), tap(5))
    assert len(await rows(maker)) == 1
    assert (await mine(maker, joined.id)).finished_at is not None
