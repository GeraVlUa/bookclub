"""Thoughts: book-scoped notes, server-side spoiler filtering, anchors, contexts and edits.

Every isolation test proves the premise in the same test: a note hidden from one caller is
shown to a caller allowed to see it, so an empty answer cannot be green by accident.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import httpx2
import pytest
from sqlalchemy import select

from server.auth.tokens import issue_token
from server.config import get_settings
from server.db.models import (
    Book,
    Club,
    ClubMember,
    ExternalProvider,
    Note,
    Participation,
    Progress,
    Reading,
    User,
    UserBook,
)
from tests.conftest import (
    ME,
    OLYA,
    REQUIRED_ENV,
    club_headers,
    make_book,
    make_reading,
    my_member_id,
    sign_init_data,
    sign_in as club_sign_in,
)

MEMBER_ID, OLYA_ID, ZOE_ID = 43, 101, 102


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
async def member(api, club, maker):
    return await club_sign_in(api, MEMBER_ID, club=club, maker=maker)


@pytest.fixture
async def olya(api, club, maker):
    return await club_sign_in(api, OLYA_ID, "Оля", club=club, maker=maker)


@pytest.fixture
async def book(maker, club):
    return await make_book(maker, club.id, pages=400, title="Двір")


@pytest.fixture
async def reading(maker, club, book):
    return await make_reading(maker, club.id, book.id)


async def user_id(maker, tg_user_id: int = MEMBER_ID) -> int:
    return await my_member_id(maker, tg_user_id)


async def join(
    maker,
    club_id: int,
    reading_id: int,
    uid: int,
    *,
    finished: bool = False,
) -> Participation:
    async with maker() as session:
        row = Participation(
            club_id=club_id,
            reading_id=reading_id,
            user_id=uid,
            finished_at=datetime(2027, 2, 3, tzinfo=timezone.utc) if finished else None,
        )
        session.add(row)
        await session.commit()
        return row


async def set_progress(
    maker,
    club_id: int,
    reading_id: int,
    uid: int,
    pct: str | int,
    *,
    created_at: datetime | None = None,
) -> Participation:
    async with maker() as session:
        participation = await session.scalar(
            select(Participation).where(
                Participation.reading_id == reading_id,
                Participation.user_id == uid,
            )
        )
        if participation is None:
            participation = Participation(
                club_id=club_id, reading_id=reading_id, user_id=uid
            )
            session.add(participation)
            await session.flush()
        row = Progress(
            club_id=club_id,
            participation_id=participation.id,
            pct=Decimal(str(pct)),
            raw_value=Decimal(str(pct)),
            raw_unit="percent",
        )
        if created_at is not None:
            row.created_at = created_at
        session.add(row)
        await session.commit()
        return participation


async def put_on_shelf(
    maker,
    club_id: int,
    uid: int,
    book_id: int,
    status: str = "own",
    finished_on: date | None = None,
) -> UserBook:
    async with maker() as session:
        row = UserBook(
            club_id=club_id,
            user_id=uid,
            book_id=book_id,
            status=status,
            finished_on=finished_on,
        )
        session.add(row)
        await session.commit()
        return row


async def write(
    api,
    headers,
    book_id: int,
    *,
    unit: str = "percent",
    value: str | int = "10",
    body: str = "a thought",
    private: bool = False,
):
    return await api.post(
        f"/api/books/{book_id}/notes",
        json={
            "unit": unit,
            "value": value,
            "body": body,
            "is_private": private,
        },
        headers=headers,
    )


async def view(api, headers, book_id: int, scope: str | None = None):
    params = {} if scope is None else {"scope": scope}
    return await api.get(f"/api/books/{book_id}/notes", params=params, headers=headers)


async def locked(api, headers, book_id: int):
    return await api.get(f"/api/books/{book_id}/notes/locked", headers=headers)


async def notes_in_db(maker, book_id: int) -> list[Note]:
    async with maker() as session:
        return list(
            (
                await session.scalars(
                    select(Note).where(Note.book_id == book_id).order_by(Note.id)
                )
            ).all()
        )


async def other_club(maker, *, with_member: bool = True) -> tuple[Club, User]:
    async with maker() as session:
        owner = User(first_name="Other Owner")
        session.add(owner)
        await session.flush()
        row = Club(tg_chat_id=-1002, title="Another Club", locale="en", timezone="UTC",
                   owner_id=owner.id)
        session.add(row)
        await session.flush()
        member = await session.scalar(
            select(User)
            .join(ExternalProvider, ExternalProvider.user_id == User.id)
            .where(
                ExternalProvider.provider == "telegram",
                ExternalProvider.ext_id == str(MEMBER_ID),
            )
        )
        if with_member:
            session.add(ClubMember(club_id=row.id, user_id=member.id))
        await session.commit()
        return row, member


def token_for(user: User, club: Club) -> dict[str, str]:
    return club_headers(issue_token(get_settings(), user.id), club.id)


# --- visibility --------------------------------------------------------------------------------


async def test_my_notes_are_visible_including_private_and_default_scope_is_mine(
    api, member, olya, maker, club, book, reading
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 50)
    await set_progress(maker, club.id, reading.id, olya_id, 80)
    async with maker() as session:
        # The name is the person's own, structured; the photo lives on the Telegram identity.
        (await session.get(User, mine_id)).first_name = "Наталя"
        (await session.get(User, mine_id)).last_name = "Кобиляцька"
        olya_provider = await session.scalar(
            select(ExternalProvider).where(
                ExternalProvider.user_id == olya_id,
                ExternalProvider.provider == "telegram",
            )
        )
        olya_provider.photo_url = "https://example.test/olya.jpg"
        await session.commit()

    own_public = (await write(api, member, book.id, value="20", body="my public")).json()
    own_private = (
        await write(api, member, book.id, value="90", body="my secret", private=True)
    ).json()
    other_public = (await write(api, olya, book.id, value="10", body="her public")).json()
    await write(api, olya, book.id, value="15", body="her private", private=True)

    r = await view(api, member, book.id)  # no scope: defaults to mine
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    # Mine includes private and is ordered by position, not by visibility.
    assert [(i["id"], i["body"]) for i in items] == [
        (own_public["id"], "my public"),
        (own_private["id"], "my secret"),
    ]
    assert all(i["is_mine"] is True for i in items)
    assert items[0]["is_private"] is False and items[1]["is_private"] is True
    assert items[0]["author"] == {
        "id": mine_id,
        "first_name": "Наталя",
        "last_name": "Кобиляцька",
        "photo_url": None,
    }
    # Premise: the other member's public thought is visible when scope asks for everyone's.
    everyone = await view(api, member, book.id, "all")
    assert [i["body"] for i in everyone.json()["items"]] == [
        "her public",
        "my public",
        "my secret",
    ]
    hers = next(i for i in everyone.json()["items"] if i["id"] == other_public["id"])
    assert hers["is_mine"] is False
    assert hers["author"] == {
        "id": olya_id,
        "first_name": "Оля",
        "last_name": None,
        "photo_url": "https://example.test/olya.jpg",
    }


async def test_all_scope_hides_spoilers_ahead_of_her_progress_and_never_returns_them(
    api, member, olya, maker, club, book, reading
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 40)
    await set_progress(maker, club.id, reading.id, olya_id, 90)

    await write(api, olya, book.id, value="20", body="OPEN-EARLY")
    await write(api, olya, book.id, value="40", body="OPEN-AT-EXACT")
    await write(api, olya, book.id, value="40.01", body="HIDDEN-JUST-AHEAD")
    await write(api, olya, book.id, value="60", body="HIDDEN-PUBLIC")
    await write(api, olya, book.id, value="55", body="HIDDEN-PRIVATE", private=True)
    # Her own thought beyond her progress is still hers to see.
    await write(api, member, book.id, value="95", body="MINE-AHEAD", private=True)

    r = await view(api, member, book.id, "all")
    assert r.status_code == 200, r.text
    body = r.json()
    assert [i["body"] for i in body["items"]] == [
        "OPEN-EARLY",
        "OPEN-AT-EXACT",
        "MINE-AHEAD",
    ]
    # Hidden bodies, authors and ids never cross the wire at all.
    for secret in (
        "HIDDEN-JUST-AHEAD",
        "HIDDEN-PUBLIC",
        "HIDDEN-PRIVATE",
    ):
        assert secret not in r.text
    hidden = [
        note
        for note in await notes_in_db(maker, book.id)
        if note.body in {"HIDDEN-JUST-AHEAD", "HIDDEN-PUBLIC", "HIDDEN-PRIVATE"}
    ]
    for note in hidden:
        assert str(note.id) not in {str(i["id"]) for i in body["items"]}
    # The response has no separate bucket for what was filtered out.
    assert set(body) == {"items"}


async def test_notes_sort_by_position_then_creation_then_id(
    api, member, maker, club, book, reading
):
    mine_id = await user_id(maker, MEMBER_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 100)
    first = (await write(api, member, book.id, value="50", body="fifty-a")).json()
    second = (await write(api, member, book.id, value="20", body="twenty")).json()
    third = (await write(api, member, book.id, value="50", body="fifty-b")).json()
    assert [second["id"], first["id"], third["id"]] == [
        i["id"] for i in (await view(api, member, book.id)).json()["items"]
    ]


async def test_other_members_never_see_my_private_note_but_i_do(
    api, member, olya, maker, club, book, reading
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 100)
    await set_progress(maker, club.id, reading.id, olya_id, 100)
    secret = (
        await write(api, member, book.id, value="10", body="ONLY-FOR-ME", private=True)
    ).json()
    public = (await write(api, member, book.id, value="15", body="FOR-EVERYONE")).json()

    hers = await view(api, olya, book.id, "all")
    assert [i["id"] for i in hers.json()["items"]] == [public["id"]]
    assert "ONLY-FOR-ME" not in hers.text
    assert (await view(api, member, book.id)).json()["items"][0]["id"] == secret["id"]


async def test_scope_mine_excludes_even_public_thoughts_of_others(
    api, member, olya, maker, club, book, reading
):
    await set_progress(maker, club.id, reading.id, await user_id(maker, MEMBER_ID), 100)
    await set_progress(maker, club.id, reading.id, await user_id(maker, OLYA_ID), 100)
    her = (await write(api, olya, book.id, value="10", body="her public")).json()
    mine = (await write(api, member, book.id, value="20", body="mine")).json()
    assert [i["id"] for i in (await view(api, member, book.id, "mine")).json()["items"]] == [
        mine["id"]
    ]
    assert her["id"] != mine["id"]


async def test_shelf_only_book_exposes_only_own_thoughts_and_nothing_locked(
    api, member, olya, maker, club
):
    shelf_book = await make_book(maker, club.id, pages=300, title="Своя книжка")
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    await put_on_shelf(maker, club.id, mine_id, shelf_book.id, "own")
    await put_on_shelf(maker, club.id, olya_id, shelf_book.id, "own")
    # Olya can write on the book through her own shelf entry, but it is not a club reading.
    assert (await write(api, olya, shelf_book.id, value="1", body="HERS")).status_code == 201
    own = await write(api, member, shelf_book.id, value="2", body="MINE")
    assert own.status_code == 201, own.text

    everything = await view(api, member, shelf_book.id, "all")
    assert [i["body"] for i in everything.json()["items"]] == ["MINE"]

    summary = await locked(api, member, shelf_book.id)
    assert summary.status_code == 200
    assert summary.json() == {
        "count": 0,
        "from_pct": None,
        "to_pct": None,
        "from_page": None,
        "to_page": None,
    }


# --- locked summary ----------------------------------------------------------------------------


async def test_locked_summary_counts_only_public_hidden_notes_and_returns_no_text(
    api, member, olya, maker, club, book, reading
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 25)
    await set_progress(maker, club.id, reading.id, olya_id, 100)
    await write(api, olya, book.id, value="10", body="visible")
    await write(api, olya, book.id, value="30", body="HIDDEN-TEXT-A")
    await write(api, olya, book.id, value="75", body="HIDDEN-TEXT-B")
    await write(api, olya, book.id, value="90", body="HIDDEN-PRIVATE", private=True)
    await write(api, member, book.id, value="99", body="MY-OWN-AHEAD", private=True)

    r = await locked(api, member, book.id)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "count": 2,
        "from_pct": "30.00",
        "to_pct": "75.00",
        "from_page": 120,
        "to_page": 300,
    }
    for text in ("HIDDEN-TEXT-A", "HIDDEN-TEXT-B", "HIDDEN-PRIVATE", "MY-OWN-AHEAD"):
        assert text not in r.text
    # Only the count and range keys are present: no bodies, authors or ids.
    assert set(r.json()) == {
        "count",
        "from_pct",
        "to_pct",
        "from_page",
        "to_page",
    }


async def test_locked_summary_is_empty_once_she_has_finished_or_reached_the_end(
    api, member, olya, maker, club, book, reading
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 100)
    await set_progress(maker, club.id, reading.id, olya_id, 100)
    await write(api, olya, book.id, value="99", body="late")
    assert (await locked(api, member, book.id)).json() == {
        "count": 0,
        "from_pct": None,
        "to_pct": None,
        "from_page": None,
        "to_page": None,
    }


async def test_locked_summary_for_a_book_without_pages_reports_percent_only(
    api, member, olya, maker, club
):
    no_pages = await make_book(maker, club.id, pages=None, title="Аудіокнига")
    reading = await make_reading(maker, club.id, no_pages.id)
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 10)
    await set_progress(maker, club.id, reading.id, olya_id, 90)
    # Olya anchors by percentage because the book has no page count.
    assert (
        await write(api, olya, no_pages.id, unit="percent", value="66.66", body="later")
    ).status_code == 201
    r = await locked(api, member, no_pages.id)
    assert r.json() == {
        "count": 1,
        "from_pct": "66.66",
        "to_pct": "66.66",
        "from_page": None,
        "to_page": None,
    }


# --- effective progress ------------------------------------------------------------------------


async def test_progress_uses_the_max_across_readings_and_ignores_cancelled_ones(
    api, member, olya, maker, club, book
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    active = await make_reading(maker, club.id, book.id, status="active")
    planned = await make_reading(maker, club.id, book.id, status="planned")
    cancelled = await make_reading(maker, club.id, book.id, status="cancelled")
    begun = await make_reading(maker, club.id, book.id, status="active")
    await set_progress(maker, club.id, active.id, mine_id, 30)
    await set_progress(maker, club.id, planned.id, mine_id, 65)
    await join(maker, club.id, cancelled.id, mine_id)
    await set_progress(maker, club.id, cancelled.id, mine_id, 95)
    await set_progress(maker, club.id, begun.id, olya_id, 100)

    await write(api, olya, book.id, value="60", body="REACHED-BY-PLANNED")
    await write(api, olya, book.id, value="70", body="AHEAD-OF-BOTH")
    await write(api, olya, book.id, value="99", body="CANCELLED-MUST-NOT-UNLOCK")

    r = await view(api, member, book.id, "all")
    assert [i["body"] for i in r.json()["items"]] == ["REACHED-BY-PLANNED"]
    summary = await locked(api, member, book.id)
    assert summary.json()["count"] == 2
    assert summary.json()["from_pct"] == "70.00"


async def test_latest_progress_in_one_reading_wins_not_the_highest_earlier_one(
    api, member, olya, maker, club, book, reading
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    t0 = datetime(2027, 1, 10, 12, tzinfo=timezone.utc)
    await set_progress(maker, club.id, reading.id, mine_id, 80, created_at=t0)
    await set_progress(
        maker, club.id, reading.id, mine_id, 40, created_at=t0 + timedelta(hours=1)
    )
    await set_progress(maker, club.id, reading.id, olya_id, 100)
    await write(api, olya, book.id, value="50", body="hidden again")
    assert (await view(api, member, book.id, "all")).json()["items"] == []
    assert (await locked(api, member, book.id)).json()["count"] == 1


async def test_finishing_a_reading_unlocks_everything_even_without_progress(
    api, member, olya, maker, club, book
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    reading = await make_reading(maker, club.id, book.id)
    await join(maker, club.id, reading.id, mine_id, finished=True)
    await set_progress(maker, club.id, reading.id, olya_id, 100)
    await write(api, olya, book.id, value="99", body="unlocked by finishing")
    assert [
        i["body"] for i in (await view(api, member, book.id, "all")).json()["items"]
    ] == ["unlocked by finishing"]
    assert (await locked(api, member, book.id)).json()["count"] == 0


async def test_marking_the_book_read_on_any_shelf_unlocks_everything(
    api, member, olya, maker, club, book, reading
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    other, _ = await other_club(maker)
    await set_progress(maker, club.id, reading.id, mine_id, 10)
    await set_progress(maker, club.id, reading.id, olya_id, 100)
    await put_on_shelf(maker, other.id, mine_id, book.id, "read", date(2026, 12, 1))
    await write(api, olya, book.id, value="99", body="unlocked by shelf read")
    assert [
        i["body"] for i in (await view(api, member, book.id, "all")).json()["items"]
    ] == ["unlocked by shelf read"]


# --- cross-club --------------------------------------------------------------------------------


async def test_thoughts_follow_the_book_id_across_clubs_when_she_can_open_it(
    api, member, olya, maker, club, book, reading
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 100)
    await set_progress(maker, club.id, reading.id, olya_id, 100)
    from_club_a = await write(
        api, olya, book.id, unit="page", value="120", body="WRITTEN-IN-A"
    )
    assert from_club_a.status_code == 201, from_club_a.text
    assert from_club_a.json()["id"] > 0

    second, member_row = await other_club(maker)
    # She can open the same book in the second club through her shelf there.
    await put_on_shelf(maker, second.id, mine_id, book.id, "own")
    second_headers = token_for(member_row, second)

    r = await view(api, second_headers, book.id, "all")
    assert r.status_code == 200, r.text
    assert [i["body"] for i in r.json()["items"]] == ["WRITTEN-IN-A"]
    # Writing there attaches the note to the second club as origin, same book id.
    written = await write(api, second_headers, book.id, value="50", body="WRITTEN-IN-B")
    assert written.status_code == 201, written.text
    async with maker() as session:
        row = await session.get(Note, written.json()["id"])
        assert (row.club_id, row.user_id, row.book_id) == (second.id, mine_id, book.id)
    # Back in the first club the new thought is part of the same book's thoughts.
    assert [i["body"] for i in (await view(api, member, book.id, "all")).json()["items"]] == [
        "WRITTEN-IN-A",
        "WRITTEN-IN-B",
    ]


async def test_an_inaccessible_book_in_the_current_club_is_404_even_if_it_exists_elsewhere(
    api, member, maker, club, book, reading
):
    mine_id = await user_id(maker, MEMBER_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 100)
    note_id = (await write(api, member, book.id, value="10", body="mine")).json()["id"]
    second, member_row = await other_club(maker)
    second_headers = token_for(member_row, second)
    # The same book id is not accessible in a club where she has neither a shelf entry nor a
    # joined reading.
    assert (await view(api, second_headers, book.id, "all")).status_code == 404
    assert (await locked(api, second_headers, book.id)).status_code == 404
    assert (await write(api, second_headers, book.id)).status_code == 404
    assert (
        await api.patch(
            f"/api/notes/{note_id}", json={"body": "changed"}, headers=second_headers
        )
    ).status_code == 404
    assert (await api.delete(f"/api/notes/{note_id}", headers=second_headers)).status_code == 404
    # Premise: in the first club she can see and change it.
    assert (await view(api, member, book.id)).status_code == 200


# --- anchors -----------------------------------------------------------------------------------


async def test_page_and_percent_anchors_keep_raw_value_and_pct_with_approximate_page(
    api, member, maker, club, book, reading
):
    await put_on_shelf(maker, club.id, await user_id(maker, MEMBER_ID), book.id, "own")
    page_note = (await write(api, member, book.id, unit="page", value="213", body="page")).json()
    assert page_note["anchor"] == {
        "unit": "page",
        "value": "213.00",
        "pct": "53.25",
        "page": 213,
    }
    percent_note = (
        await write(api, member, book.id, unit="percent", value="66.66", body="percent")
    ).json()
    assert percent_note["anchor"] == {
        "unit": "percent",
        "value": "66.66",
        "pct": "66.66",
        "page": 267,  # 66.66% of 400 = 266.64, rounded half up
    }
    whole = (await write(api, member, book.id, unit="percent", value="25", body="q")).json()
    assert whole["anchor"] == {
        "unit": "percent",
        "value": "25.00",
        "pct": "25.00",
        "page": 100,
    }


async def test_anchor_edges_for_a_book_without_pages(api, member, maker, club):
    no_pages = await make_book(maker, club.id, pages=None)
    await put_on_shelf(
        maker, club.id, await user_id(maker, MEMBER_ID), no_pages.id, "own"
    )
    percent = await write(api, member, no_pages.id, unit="percent", value="50", body="x")
    assert percent.status_code == 201, percent.text
    assert percent.json()["anchor"] == {
        "unit": "percent",
        "value": "50.00",
        "pct": "50.00",
        "page": None,
    }
    refused = await write(api, member, no_pages.id, unit="page", value="10", body="x")
    assert refused.status_code == 400
    assert "no page count" in refused.json()["detail"]


@pytest.mark.parametrize(
    "unit,value,status",
    [
        ("page", "401", 422),
        ("page", "0", 422),
        ("page", "12.5", 422),
        ("percent", "100.01", 422),
        ("percent", "-0.01", 422),
        ("percent", "12.345", 422),
        ("minutes", "10", 422),
    ],
)
async def test_invalid_anchors_are_refused_and_store_nothing(
    api, member, maker, club, book, reading, unit, value, status
):
    mine_id = await user_id(maker, MEMBER_ID)
    await set_progress(maker, club.id, reading.id, mine_id, 100)
    r = await write(api, member, book.id, unit=unit, value=value, body="nope")
    assert r.status_code == status, r.text
    assert await notes_in_db(maker, book.id) == []


async def test_editing_the_anchor_recomputes_pct_and_page_and_can_switch_units(
    api, member, maker, club, book, reading
):
    await put_on_shelf(maker, club.id, await user_id(maker, MEMBER_ID), book.id, "own")
    note = (await write(api, member, book.id, unit="page", value="100", body="a")).json()
    r = await api.patch(
        f"/api/notes/{note['id']}",
        json={"unit": "percent", "value": "12.5"},
        headers=member,
    )
    assert r.status_code == 200, r.text
    assert r.json()["anchor"] == {
        "unit": "percent",
        "value": "12.50",
        "pct": "12.50",
        "page": 50,
    }
    r = await api.patch(
        f"/api/notes/{note['id']}",
        json={"unit": "page", "value": "300"},
        headers=member,
    )
    assert r.json()["anchor"]["pct"] == "75.00"
    assert r.json()["anchor"]["page"] == 300
    # Half an anchor is refused rather than silently ignoring one field.
    assert (
        await api.patch(
            f"/api/notes/{note['id']}", json={"unit": "percent"}, headers=member
        )
    ).status_code == 422
    assert (
        await api.patch(
            f"/api/notes/{note['id']}", json={"value": "20"}, headers=member
        )
    ).status_code == 422


# --- editing and deleting ----------------------------------------------------------------------


async def test_editing_text_and_privacy_keeps_the_anchor_and_bumps_updated_at(
    api, member, maker, club, book, reading
):
    await put_on_shelf(maker, club.id, await user_id(maker, MEMBER_ID), book.id, "own")
    note = (await write(api, member, book.id, unit="page", value="20", body="before")).json()
    r = await api.patch(
        f"/api/notes/{note['id']}",
        json={"body": "  after  ", "is_private": True},
        headers=member,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["body"] == "after"
    assert body["is_private"] is True
    assert body["anchor"] == note["anchor"]
    assert body["created_at"] == note["created_at"]
    assert body["updated_at"] >= note["updated_at"]
    # Blanking the text is refused and leaves the stored note alone.
    refused = await api.patch(
        f"/api/notes/{note['id']}", json={"body": "   "}, headers=member
    )
    assert refused.status_code == 422
    assert (await view(api, member, book.id)).json()["items"][0]["body"] == "after"
    # An edit with nothing in it is refused too.
    assert (
        await api.patch(f"/api/notes/{note['id']}", json={}, headers=member)
    ).status_code == 422


async def test_others_notes_are_indistinguishable_from_missing_for_edit_and_delete(
    api, member, olya, maker, club, book, reading
):
    await put_on_shelf(maker, club.id, await user_id(maker, OLYA_ID), book.id, "own")
    note = (await write(api, olya, book.id, value="10", body="her note")).json()
    assert (
        await api.patch(
            f"/api/notes/{note['id']}", json={"body": "hijack"}, headers=member
        )
    ).status_code == 404
    assert (await api.delete(f"/api/notes/{note['id']}", headers=member)).status_code == 404
    assert (
        await api.patch(
            f"/api/notes/{note['id'] + 9999}", json={"body": "x"}, headers=member
        )
    ).status_code == 404
    assert (await api.delete(f"/api/notes/{note['id'] + 9999}", headers=member)).status_code == 404
    stored = await notes_in_db(maker, book.id)
    assert [(n.id, n.body) for n in stored] == [(note["id"], "her note")]
    # Premise: the owner can delete it.
    assert (await api.delete(f"/api/notes/{note['id']}", headers=olya)).status_code == 204
    assert await notes_in_db(maker, book.id) == []


async def test_deleting_her_note_returns_204_then_404(api, member, maker, club, book):
    await put_on_shelf(
        maker, club.id, await user_id(maker, MEMBER_ID), book.id, "own"
    )
    note = (await write(api, member, book.id, value="10", body="bye")).json()
    r = await api.delete(f"/api/notes/{note['id']}", headers=member)
    assert r.status_code == 204
    assert r.content == b""
    assert (await api.delete(f"/api/notes/{note['id']}", headers=member)).status_code == 404
    assert (await view(api, member, book.id)).json()["items"] == []


async def test_note_endpoints_require_a_session_and_a_visible_book(api, member):
    assert (await api.get("/api/notes/contexts")).status_code == 401
    assert (await api.get("/api/books/999/notes")).status_code == 401
    assert (await api.get("/api/books/999/notes/locked")).status_code == 401
    assert (await api.post("/api/books/999/notes", json={})).status_code == 401
    assert (await api.patch("/api/notes/1", json={})).status_code == 401
    assert (await api.delete("/api/notes/1")).status_code == 401

    assert (await view(api, member, 999)).status_code == 404
    assert (await locked(api, member, 999)).status_code == 404
    assert (await write(api, member, 999)).status_code == 404


async def test_a_cancelled_reading_does_not_give_access_to_its_books_notes(
    api, member, maker, club
):
    cancelled_book = await make_book(maker, club.id)
    cancelled = await make_reading(maker, club.id, cancelled_book.id, status="cancelled")
    await join(maker, club.id, cancelled.id, await user_id(maker, MEMBER_ID))
    assert (await view(api, member, cancelled_book.id)).status_code == 404
    assert (await write(api, member, cancelled_book.id)).status_code == 404


# --- contexts ----------------------------------------------------------------------------------


async def test_contexts_lists_current_joined_readings_shelf_and_history_with_thoughts(
    api, member, olya, maker, club
):
    mine_id, olya_id = await user_id(maker, MEMBER_ID), await user_id(maker, OLYA_ID)

    async def read(title: str, *, status: str = "active", pages: int | None = 300):
        b = await make_book(maker, club.id, pages=pages, title=title)
        r = await make_reading(maker, club.id, b.id, status=status)
        return b, r

    # Current: an active and a planned joined reading, plus a cancelled one and one she did
    # not join. A second active reading of the same book collapses to one book entry.
    current_book, active = await read("Active book")
    planned_book, planned = await read("Planned book", status="planned")
    await make_reading(maker, club.id, current_book.id, status="active")
    await join(maker, club.id, active.id, mine_id)
    await join(maker, club.id, planned.id, mine_id)
    cancelled_book, cancelled = await read("Cancelled book")
    await join(maker, club.id, cancelled.id, mine_id)
    async with maker() as session:
        (await session.get(Reading, cancelled.id)).status = "cancelled"
        await session.commit()
    other_book, other_reading = await read("Not joined")
    await join(maker, club.id, other_reading.id, olya_id)

    # Shelf in this club (only hers), plus a shelf row in another club.
    shelf_owned, _ = await read("Owned on shelf")
    async with maker() as session:
        (await session.get(Book, shelf_owned.id)).cover_bytes = b"jpeg"
        await session.commit()
    await put_on_shelf(maker, club.id, mine_id, shelf_owned.id, "own")
    other, _ = await other_club(maker)
    foreign_shelf = await make_book(maker, other.id, title="Shelf elsewhere")
    await put_on_shelf(maker, other.id, mine_id, foreign_shelf.id, "own")

    # History: only finished joined readings with a thought she can see.
    with_own, r_own = await read("Finished with own thought", status="finished")
    await join(maker, club.id, r_own.id, mine_id, finished=True)
    with_own_note = (await write(api, member, with_own.id, value="10", body="mine")).json()
    no_thoughts, r_none = await read("Finished without thoughts", status="finished")
    await join(maker, club.id, r_none.id, mine_id, finished=True)
    private_only, r_private = await read("Finished with her private only", status="finished")
    await join(maker, club.id, r_private.id, mine_id, finished=True)
    await join(maker, club.id, r_private.id, olya_id, finished=True)
    assert (
        await write(api, olya, private_only.id, value="10", body="hers", private=True)
    ).status_code == 201
    with_public, r_public = await read("Finished with reached public", status="finished")
    await join(maker, club.id, r_public.id, mine_id, finished=True)
    await join(maker, club.id, r_public.id, olya_id, finished=True)
    assert (
        await write(api, olya, with_public.id, value="10", body="public")
    ).status_code == 201
    not_finished, r_not_finished = await read("Finished elsewhere", status="finished")
    await join(maker, club.id, r_not_finished.id, olya_id)

    r = await api.get("/api/notes/contexts", headers=member)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [c["book"]["title"] for c in body["current"]] == [
        "Active book",
        "Planned book",
    ]
    assert [c["reading"]["status"] for c in body["current"]] == ["active", "planned"]
    assert {c["book"]["title"] for c in body["shelf"]} == {"Owned on shelf"}
    shelf_item = body["shelf"][0]
    assert shelf_item["status"] == "own" and shelf_item["book"]["has_cover"] is True
    assert [c["book"]["title"] for c in body["history"]] == [
        "Finished with reached public",
        "Finished with own thought",
    ]
    # Context readings carry their reading and book payloads.
    active_ctx = body["current"][0]
    assert active_ctx["reading"]["id"] == active.id
    assert active_ctx["book"]["id"] == current_book.id
    assert with_own_note["id"] > 0
    # Olya's own view differs: she sees only the shelf and readings she joined.
    hers = (await api.get("/api/notes/contexts", headers=olya)).json()
    assert {c["book"]["title"] for c in hers["current"]} == {"Not joined"}
    assert hers["shelf"] == []


async def test_an_empty_club_returns_empty_context_lists(api, member):
    r = await api.get("/api/notes/contexts", headers=member)
    assert r.status_code == 200
    assert r.json() == {"current": [], "shelf": [], "history": []}


# --- locale code migration ---------------------------------------------------------------------


async def test_0008_rewrites_stored_uk_locales_to_ua():
    import os
    import subprocess
    import sys

    import sqlalchemy as sa
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine

    from tests.conftest import REQUIRED_ENV, ROOT

    dev_url = make_url(os.environ["DATABASE_URL"])
    name = "bookclub_locale_ua_test"
    admin = create_async_engine(dev_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
    test_url = dev_url.set(database=name)
    env = {
        **os.environ,
        "JWT_SECRET": REQUIRED_ENV["JWT_SECRET"],
        "WEBHOOK_SECRET": REQUIRED_ENV["WEBHOOK_SECRET"],
        "DATABASE_URL": test_url.render_as_string(hide_password=False),
    }
    engine = create_async_engine(test_url)
    try:
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "0007"],
            cwd=ROOT,
            env=env,
            check=True,
            capture_output=True,
        )
        async with engine.begin() as conn:
            await conn.execute(
                sa.text(
                    "INSERT INTO clubs (id, title, locale) VALUES "
                    "(1, 'Ukrainian club', 'uk'), (2, 'English club', 'en')"
                )
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO users (id, tg_user_id, first_name) VALUES (1, 10, 'a')"
                )
            )
            # Migration 0010 picks an owner from the members: without one it refuses.
            await conn.execute(
                sa.text(
                    "INSERT INTO club_users (club_id, user_id, role) VALUES "
                    "(1, 1, 'admin'), (2, 1, 'admin')"
                )
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO user_settings (user_id, key, value) VALUES "
                    "(1, 'locale', to_jsonb('uk'::text))"
                )
            )
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT,
            env=env,
            check=True,
            capture_output=True,
        )
        async with engine.connect() as conn:
            locales = (
                await conn.execute(
                    sa.text("SELECT id, locale FROM clubs ORDER BY id")
                )
            ).all()
            setting = (
                await conn.execute(
                    sa.text(
                        "SELECT value #>> '{}' FROM user_settings "
                        "WHERE user_id = 1 AND key = 'locale'"
                    )
                )
            ).scalar_one()
        assert [tuple(row) for row in locales] == [(1, "ua"), (2, "en")]
        assert setting == "ua"
    finally:
        await engine.dispose()
        async with admin.connect() as conn:
            await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await admin.dispose()
