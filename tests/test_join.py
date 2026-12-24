"""POST /api/readings/{id}/join.

Joining is the member's first act: everything the home screen says about her starts from the row
written here. Every refusal test has a premise in the same test (the thing refused is shown to
work without the one condition under test), so a refusal cannot be green for another reason.
"""

import asyncio
from datetime import date

import httpx2
import pytest
from sqlalchemy import func, select

from server.auth.tokens import issue_token
from server.config import get_settings
from server.db.models import Book, Club, ClubMember, ExternalProvider, User, Participation, Reading
from tests.conftest import club_headers, my_member_id, sign_in as club_sign_in

ME, OLYA = 43, 101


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


async def sign_in(api, user_id: int, name: str = "Ann", club=None, maker=None) -> dict:
    return await club_sign_in(api, user_id, name, club=club, maker=maker)


@pytest.fixture
async def me(api, club, maker):
    return await sign_in(api, ME, club=club, maker=maker)


@pytest.fixture
async def olya(api, club, maker):
    return await sign_in(api, OLYA, "Оля", club=club, maker=maker)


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


async def make_book(maker, club_id: int, title: str = "Твоя вина") -> Book:
    async with maker() as session:
        row = Book(club_id=club_id, title=title, author="М. Р.", pages=300)
        session.add(row)
        await session.commit()
        return row


async def make_reading(maker, club_id: int, book_id: int, status="planned", label=None) -> Reading:
    async with maker() as session:
        row = Reading(
            club_id=club_id, book_id=book_id, status=status, group_label=label,
            starts_on=date(2027, 1, 6), ends_on=date(2027, 2, 3),
        )
        session.add(row)
        await session.commit()
        return row


@pytest.fixture
async def reading(maker, club):
    return await make_reading(maker, club.id, (await make_book(maker, club.id)).id)


async def participations(maker, reading_id: int | None = None) -> list[Participation]:
    async with maker() as session:
        query = select(Participation).order_by(Participation.id)
        if reading_id is not None:
            query = query.where(Participation.reading_id == reading_id)
        return list((await session.scalars(query)).all())


def join_url(reading_id: int) -> str:
    return f"/api/readings/{reading_id}/join"


# --- the happy path ------------------------------------------------------------------------------


async def test_joining_creates_a_participation(api, me, maker, club, reading):
    r = await api.post(join_url(reading.id), headers=me)
    assert r.status_code == 201, r.text
    (row,) = await participations(maker)
    assert (row.club_id, row.reading_id, row.user_id) == (
        club.id, reading.id, await my_member_id(maker, ME),
    )
    body = r.json()
    assert body["id"] == row.id and body["reading_id"] == reading.id
    assert body["user_id"] == row.user_id and body["joined_at"]


@pytest.mark.parametrize("status", ["planned", "active"])
async def test_a_planned_or_active_reading_can_be_joined(api, me, maker, club, status):
    r = await make_reading(maker, club.id, (await make_book(maker, club.id)).id, status=status)
    assert (await api.post(join_url(r.id), headers=me)).status_code == 201


async def test_joining_twice_is_idempotent(api, me, maker, reading):
    first = await api.post(join_url(reading.id), headers=me)
    again = await api.post(join_url(reading.id), headers=me)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()  # the same row, with its original joined_at
    assert len(await participations(maker, reading.id)) == 1


async def test_two_taps_at_once_make_one_participation(api, me, maker, reading):
    """The same person on two devices, or a double tap on a slow connection. Many at once, so a
    read-then-insert would have several of them see 'absent'."""
    responses = await asyncio.gather(*[api.post(join_url(reading.id), headers=me) for _ in range(12)])
    assert sorted(r.status_code for r in responses) == [200] * 11 + [201]
    assert len({r.json()["id"] for r in responses}) == 1
    assert len(await participations(maker, reading.id)) == 1


async def test_one_person_can_join_both_parallel_readings(api, me, maker, club):
    """The club genuinely runs two books at once; nothing stops her reading both."""
    one = await make_reading(maker, club.id, (await make_book(maker, club.id, "Одна")).id, label="А")
    two = await make_reading(maker, club.id, (await make_book(maker, club.id, "Друга")).id, label="Б")
    assert (await api.post(join_url(one.id), headers=me)).status_code == 201
    assert (await api.post(join_url(two.id), headers=me)).status_code == 201
    assert {p.reading_id for p in await participations(maker)} == {one.id, two.id}


async def test_two_groups_on_the_same_book_are_joined_separately(api, me, maker, club):
    b = await make_book(maker, club.id)
    a = await make_reading(maker, club.id, b.id, label="А")
    other = await make_reading(maker, club.id, b.id, label="Б")
    await api.post(join_url(a.id), headers=me)
    assert [p.reading_id for p in await participations(maker)] == [a.id]
    assert other.id not in [p.reading_id for p in await participations(maker)]


# --- what may not be joined ---------------------------------------------------------------------


@pytest.mark.parametrize("status", ["cancelled", "finished"])
async def test_a_cancelled_or_finished_reading_cannot_be_joined(api, me, maker, club, status):
    r = await make_reading(maker, club.id, (await make_book(maker, club.id)).id, status=status)
    refused = await api.post(join_url(r.id), headers=me)
    assert refused.status_code == 409
    assert status in refused.json()["detail"]
    assert await participations(maker) == []
    # Premise: the same member, the same club, a joinable reading: let in.
    live = await make_reading(maker, club.id, (await make_book(maker, club.id, "Жива")).id)
    assert (await api.post(join_url(live.id), headers=me)).status_code == 201


async def test_a_finished_reading_she_already_joined_is_still_refused(api, me, maker, club):
    """History is not edited: no idempotent 200 that would look like a fresh act on a closed round."""
    r = await make_reading(maker, club.id, (await make_book(maker, club.id)).id, status="active")
    assert (await api.post(join_url(r.id), headers=me)).status_code == 201
    async with maker() as session:
        (await session.get(Reading, r.id)).status = "finished"
        await session.commit()
    assert (await api.post(join_url(r.id), headers=me)).status_code == 409
    assert len(await participations(maker)) == 1


async def test_a_reading_that_does_not_exist_is_not_found(api, me, maker, reading):
    assert (await api.post(join_url(reading.id + 1000), headers=me)).status_code == 404
    assert await participations(maker) == []
    assert (await api.post(join_url(reading.id), headers=me)).status_code == 201  # premise


# --- another club -------------------------------------------------------------------------------


async def test_another_clubs_reading_is_not_found(api, me, maker, club, other_club, bot_session):
    foreign_book = await make_book(maker, other_club.id, "Чужа")
    foreign = await make_reading(maker, other_club.id, foreign_book.id)
    # Premise: it is joinable by one of that club's own members.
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
    zoe_headers = club_headers(issue_token(get_settings(), zoe.id), other_club.id)
    assert (await api.post(join_url(foreign.id), headers=zoe_headers)).status_code == 201
    async with maker() as session:
        await session.execute(Participation.__table__.delete())
        await session.commit()

    refused = await api.post(join_url(foreign.id), headers=me)
    assert refused.status_code == 404
    assert refused.json() == (await api.post(join_url(foreign.id + 1000), headers=me)).json()
    assert await participations(maker) == []


async def test_a_reading_of_another_club_on_our_book_is_not_found(
    api, me, maker, club, other_club
):
    """The foreign reading's book is OURS: only its club_id says whose it is."""
    ours = await make_book(maker, club.id)
    foreign = await make_reading(maker, other_club.id, ours.id)
    assert (await api.post(join_url(foreign.id), headers=me)).status_code == 404
    assert await participations(maker) == []


async def test_a_participation_of_another_club_does_not_count_as_hers(
    api, me, maker, club, other_club, reading
):
    """A row on our reading and our member but stamped with another club_id (nothing but the
    foreign key and the unique constraint stops that) is not hers: the join must not hand it back
    as if she had joined."""
    user_id = await my_member_id(maker, ME)
    async with maker() as session:
        session.add(Participation(club_id=other_club.id, reading_id=reading.id, user_id=user_id))
        await session.commit()
    with pytest.raises(RuntimeError):
        await api.post(join_url(reading.id), headers=me)
    assert [p.club_id for p in await participations(maker)] == [other_club.id]


# --- access -------------------------------------------------------------------------------------


async def test_a_member_who_left_the_group_can_still_join(api, me, maker, club, reading, bot_session):
    """Access is the club_members row, not the group: joining needs no Telegram call, so
    leaving the chat does not block the app (nothing in the app asks Telegram about members
    any more; only linking a club to a group does)."""
    assert (await api.post(join_url(reading.id), headers=me)).status_code == 201  # premise
    other = await make_reading(maker, club.id, (await make_book(maker, club.id, "Інша")).id)
    bot_session.chat_member("left", chat_id=club.tg_chat_id, user_id=ME)
    from server.auth import membership

    membership.clear_cache()
    assert (await api.post(join_url(other.id), headers=me)).status_code == 201
    assert sorted(p.reading_id for p in await participations(maker)) == sorted([reading.id, other.id])


async def test_no_token_is_refused(api, reading):
    assert (await api.post(join_url(reading.id))).status_code == 401


async def test_a_non_numeric_id_is_a_validation_error(api, me):
    assert (await api.post("/api/readings/abc/join", headers=me)).status_code == 422


async def test_joining_asks_telegram_nothing_at_all(api, me, reading, bot_session):
    # Neither the session open nor the join asks Telegram anything: access is the membership
    # row, and rights are the stored role.
    assert bot_session.get_chat_member_calls == 0
    await api.post(join_url(reading.id), headers=me)
    assert bot_session.get_chat_member_calls == 0


# --- what the rest of the app then says ---------------------------------------------------------


async def test_the_home_screen_then_says_she_has_joined(api, me, olya, maker, club, reading):
    (before,) = (await api.get("/api/home", headers=me)).json()["readings"]
    assert before["joined"] is False and before["pace_pct"] is None
    await api.post(join_url(reading.id), headers=olya)
    await api.post(join_url(reading.id), headers=me)

    (after,) = (await api.get("/api/home", headers=me)).json()["readings"]
    assert after["joined"] is True
    # Joined, nothing logged: zero is true here, and null (the unjoined answer) is not.
    assert after["my_progress"] is None and after["pace_pct"] == "0.00"
    assert [o["first_name"] for o in after["others"]] == ["Оля"]


async def test_joining_one_group_shows_nothing_of_the_other(api, me, olya, maker, club):
    b = await make_book(maker, club.id)
    a = await make_reading(maker, club.id, b.id, label="А")
    other = await make_reading(maker, club.id, b.id, label="Б")
    await api.post(join_url(other.id), headers=olya)
    await api.post(join_url(a.id), headers=me)
    shown = {r["reading"]["id"]: r for r in (await api.get("/api/home", headers=me)).json()["readings"]}
    assert shown[a.id]["joined"] and shown[a.id]["others"] == []
    assert shown[other.id]["joined"] is False and shown[other.id]["others"] == []
    assert "Оля" not in str(shown)


async def test_joining_writes_no_progress(api, me, maker, reading):
    from server.db.models import Progress

    await api.post(join_url(reading.id), headers=me)
    async with maker() as session:
        assert await session.scalar(select(func.count()).select_from(Progress)) == 0
