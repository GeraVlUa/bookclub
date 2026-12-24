"""The personal shelf: GET/POST /api/books, PATCH/DELETE /api/books/{id}, GET /api/books/stats,
cover privacy and the sync from club readings (join -> reading, finish -> read)."""

from datetime import date, datetime, timezone
from io import BytesIO
from zoneinfo import ZoneInfo

import httpx2
import pytest
from PIL import Image
from sqlalchemy import select

from server.auth.tokens import issue_token
from server.config import get_settings
from server.db.models import (
    Book,
    Club,
    ClubMember,
    ExternalProvider,
    Participation,
    Reading,
    User,
    UserBook,
)
from tests.conftest import ME, club_headers, make_book, make_reading, my_member_id, sign_in as club_sign_in

MEMBER_ID, OLYA_ID = 43, 101


def picture(width: int = 40, height: int = 60) -> bytes:
    out = BytesIO()
    Image.new("RGB", (width, height), "red").save(out, format="JPEG")
    return out.getvalue()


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
async def other_club(maker):
    async with maker() as session:
        person = User(first_name="Zoe")
        session.add(person)
        await session.flush()
        session.add(
            ExternalProvider(
                user_id=person.id, provider="telegram", ext_id="900"
            )
        )
        row = Club(tg_chat_id=-1002, title="Another Club", locale="en", timezone="UTC",
                   owner_id=person.id)
        session.add(row)
        await session.flush()
        session.add(ClubMember(club_id=row.id, user_id=person.id, role="owner"))
        await session.commit()
    row.admin_headers = club_headers(issue_token(get_settings(), person.id), row.id)
    return row


async def member_id(maker, tg_user_id: int = MEMBER_ID) -> int:
    return await my_member_id(maker, tg_user_id)


async def add(api, headers, **data):
    form = {"title": "Твоя вина", "author": "М. Р.", "pages": "432", **data}
    return await api.post("/api/books", data={k: v for k, v in form.items() if v is not None}, headers=headers)


async def entries(maker, user_id: int | None = None) -> list[UserBook]:
    async with maker() as session:
        query = select(UserBook).order_by(UserBook.book_id)
        if user_id is not None:
            query = query.where(UserBook.user_id == user_id)
        return list((await session.scalars(query)).all())


async def shelf(api, headers, **params):
    r = await api.get("/api/books", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# --- adding and listing -------------------------------------------------------------------------


async def test_adding_an_owned_book_creates_the_book_and_the_entry(api, member, club, maker):
    r = await add(api, member, status="own")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "own"
    assert (body["rating"], body["finished_on"], body["can_edit"]) == (None, None, True)
    assert body["book"]["title"] == "Твоя вина" and body["book"]["author"] == "М. Р."
    assert body["book"]["pages"] == 432 and body["book"]["has_cover"] is False
    (entry,) = await entries(maker)
    assert (entry.club_id, entry.user_id, entry.status) == (
        club.id, await member_id(maker), "own"
    )


async def test_adding_a_read_book_defaults_the_finish_date_to_today_in_the_club_zone(
    api, member, club, maker
):
    # The club's date, not the server's: Europe/Kyiv at 00:30 in winter is still yesterday in UTC.
    async with maker() as session:
        (await session.get(Club, club.id)).timezone = "Europe/Kyiv"
        await session.commit()
    r = await add(api, member, status="read", rating="4")
    assert r.status_code == 201, r.text
    expected = datetime.now(ZoneInfo("Europe/Kyiv")).date()
    assert r.json()["finished_on"] == expected.isoformat()
    assert r.json()["rating"] == 4


async def test_an_explicit_finish_date_is_kept_and_a_future_one_is_allowed(api, member):
    r = await add(api, member, status="read", finished_on="2025-03-14")
    assert r.status_code == 201
    assert r.json()["finished_on"] == "2025-03-14"


@pytest.mark.parametrize("data", [
    {"status": "own", "rating": "4"},
    {"status": "reading", "rating": "4"},
    {"status": "own", "finished_on": "2025-01-01"},
    {"status": "reading", "finished_on": "2025-01-01"},
    {"status": "read", "rating": "0"},
    {"status": "read", "rating": "6"},
    {"status": "read", "finished_on": "not-a-date"},
    {"status": "lost"},
    {"title": "   "},
    {"pages": "0"},
    {"pages": "999999"},
])
async def test_invalid_additions_are_refused(api, member, maker, data):
    r = await add(api, member, **data)
    assert r.status_code == 422, r.text
    assert await entries(maker) == []


async def test_a_cover_is_uploaded_and_served_to_her_only(api, member, olya, club, maker):
    r = await api.post("/api/books", data={"title": "Твоя вина"},
                       files={"cover": ("c.jpg", picture(), "image/jpeg")}, headers=member)
    assert r.status_code == 201, r.text
    book_id = r.json()["book"]["id"]
    assert r.json()["book"]["has_cover"] is True
    own = await api.get(f"/api/books/{book_id}/cover", headers=member)
    assert own.status_code == 200 and own.headers["content-type"] == "image/jpeg"
    # Another member cannot fetch the cover of a book that exists only on her shelf.
    assert (await api.get(f"/api/books/{book_id}/cover", headers=olya)).status_code == 404


async def test_the_shelf_is_private_to_its_owner(api, member, olya, maker, club):
    await add(api, member, status="read", rating="5", finished_on="2025-05-05")
    assert (await shelf(api, olya))["items"] == []
    assert (await shelf(api, olya))["counts"] == {"read": 0, "reading": 0, "own": 0}
    assert (await shelf(api, olya))["years"] == []
    stats = await api.get("/api/books/stats", params={"from": "2025-01-01", "to": "2025-12-31"},
                          headers=olya)
    assert stats.status_code == 200
    assert stats.json() == {
        "books_read": 0, "pages_read": 0, "discussions": 0,
        "monthly": [0] * 12, "best_month": None, "best_month_count": 0,
    }
    # Premise: the owner sees it.
    assert len((await shelf(api, member))["items"]) == 1


async def test_list_filters_by_status_and_reports_counts_under_the_same_search(
    api, member
):
    await add(api, member, title="Дюна", status="read", finished_on="2025-02-02")
    await add(api, member, title="Дюна Месія", status="reading")
    await add(api, member, title="Соляріс", status="own")
    page = await shelf(api, member)
    assert page["counts"] == {"read": 1, "reading": 1, "own": 1}
    assert page["total"] == 3 and page["page"] == 1 and page["page_size"] == 24
    only = await shelf(api, member, status="reading")
    assert [i["book"]["title"] for i in only["items"]] == ["Дюна Месія"]
    assert only["total"] == 1 and only["counts"] == page["counts"]
    search = await shelf(api, member, q="дюна")
    assert {i["book"]["title"] for i in search["items"]} == {"Дюна", "Дюна Месія"}
    assert search["counts"] == {"read": 1, "reading": 1, "own": 0}


async def test_search_treats_wildcards_as_literal_and_matches_author(api, member):
    await add(api, member, title="100% любов", author="Хтось")
    await add(api, member, title="Звичайна", author="Інша")
    assert [i["book"]["title"] for i in (await shelf(api, member, q="%"))["items"]] == ["100% любов"]
    assert [i["book"]["title"] for i in (await shelf(api, member, q="хтось"))["items"]] == ["100% любов"]


async def test_the_shelf_reports_years_with_finished_books_only(api, member):
    await add(api, member, title="Раніше", status="read", finished_on="2023-05-05")
    await add(api, member, title="Торік", status="read", finished_on="2025-05-05")
    await add(api, member, title="Цьогоріч", status="read", finished_on="2025-09-09")
    await add(api, member, title="Зараз", status="reading")
    await add(api, member, title="Просто маю", status="own")
    page = await shelf(api, member)
    assert page["years"] == [2025, 2023]
    # Years do not depend on the active status/year filters.
    filtered = await shelf(
        api, member, status="read", **{"from": "2023-01-01", "to": "2023-12-31"}
    )
    assert filtered["years"] == [2025, 2023]


async def test_pagination_walks_the_shelf(api, member):
    for n in range(5):
        await add(api, member, title=f"Книга {n}")
    first = await shelf(api, member, page=1, page_size=2)
    second = await shelf(api, member, page=2, page_size=2)
    third = await shelf(api, member, page=3, page_size=2)
    assert (len(first["items"]), len(second["items"]), len(third["items"])) == (2, 2, 1)
    assert first["total"] == 5
    ids = [i["book"]["id"] for i in first["items"] + second["items"] + third["items"]]
    assert len(set(ids)) == 5


async def test_the_year_window_limits_read_books_but_not_current_ones(api, member):
    await add(api, member, title="Рік 2024", status="read", finished_on="2024-06-01")
    await add(api, member, title="Рік 2025", status="read", finished_on="2025-06-01")
    await add(api, member, title="Зараз", status="reading")
    page = await shelf(api, member, **{"from": "2025-01-01", "to": "2025-12-31"})
    titles = [i["book"]["title"] for i in page["items"]]
    assert "Рік 2025" in titles and "Зараз" in titles and "Рік 2024" not in titles
    assert page["counts"] == {"read": 1, "reading": 1, "own": 0}
    assert (await shelf(api, member, status="read", **{"from": "2025-01-01", "to": "2025-12-31"}))["total"] == 1


@pytest.mark.parametrize("params", [
    {"from": "2025-12-31", "to": "2025-01-01"},
    {"page": 0}, {"page_size": 0}, {"page_size": 101}, {"status": "lost"},
])
async def test_bad_list_parameters_are_refused(api, member, params):
    assert (await api.get("/api/books", params=params, headers=member)).status_code == 422


# --- statistics ----------------------------------------------------------------------------------


async def test_stats_count_read_books_pages_months_and_discussions(api, member, club, maker):
    await add(api, member, title="Січень", pages="100", status="read", finished_on="2025-01-10")
    await add(api, member, title="Січень 2", pages="50", status="read", finished_on="2025-01-20")
    await add(api, member, title="Березень", pages="200", status="read", finished_on="2025-03-05")
    await add(api, member, title="Без сторінок", pages=None, status="read", finished_on="2025-03-06")
    await add(api, member, title="Не прочитано", status="reading")
    # One discussion inside the window, one outside, one cancelled.
    book = await make_book(maker, club.id, title="Клубна")
    my_id = await member_id(maker)
    for day, status in ((date(2025, 2, 1), "finished"), (date(2024, 12, 1), "finished"),
                        (date(2025, 4, 1), "cancelled")):
        reading = await make_reading(maker, club.id, book.id, status=status)
        async with maker() as session:
            (await session.get(Reading, reading.id)).discussion_at = datetime(
                day.year, day.month, day.day, 18, tzinfo=timezone.utc
            )
            session.add(Participation(club_id=club.id, reading_id=reading.id, user_id=my_id))
            await session.commit()
    r = await api.get("/api/books/stats",
                      params={"from": "2025-01-01", "to": "2025-12-31"}, headers=member)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "books_read": 4,
        "pages_read": 350,
        "discussions": 1,
        "monthly": [2, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        "best_month": 1,
        "best_month_count": 2,
    }


async def test_stats_require_a_valid_window(api, member):
    assert (await api.get("/api/books/stats", headers=member)).status_code == 422
    r = await api.get("/api/books/stats", params={"from": "2025-12-31", "to": "2025-01-01"},
                      headers=member)
    assert r.status_code == 422


# --- editing -------------------------------------------------------------------------------------


async def test_shelf_fields_change_and_a_read_book_gets_today_when_marked_read(
    api, member, maker
):
    r = await add(api, member, status="own")
    book_id = r.json()["book"]["id"]
    reading = await api.patch(f"/api/books/{book_id}", data={"status": "reading"}, headers=member)
    assert reading.status_code == 200 and reading.json()["status"] == "reading"
    read = await api.patch(f"/api/books/{book_id}", data={"status": "read", "rating": "5"},
                           headers=member)
    body = read.json()
    assert body["status"] == "read" and body["rating"] == 5
    assert body["finished_on"] == datetime.now(ZoneInfo("UTC")).date().isoformat()
    # Changing the date and clearing the rating.
    changed = await api.patch(
        f"/api/books/{book_id}",
        data={"finished_on": "2024-02-29", "clear_rating": "true"}, headers=member,
    )
    assert changed.json()["finished_on"] == "2024-02-29"
    assert changed.json()["rating"] is None
    # Leaving `read` clears the date and rating.
    own = await api.patch(f"/api/books/{book_id}", data={"status": "own", "rating": "3"},
                          headers=member)
    assert own.status_code == 422  # a rating does not belong to an unread book
    own = await api.patch(f"/api/books/{book_id}", data={"status": "own"}, headers=member)
    assert (own.json()["status"], own.json()["finished_on"], own.json()["rating"]) == (
        "own", None, None
    )


async def test_book_details_are_editable_only_while_not_in_a_club_reading(
    api, member, club, maker, olya
):
    r = await add(api, member)
    book_id = r.json()["book"]["id"]
    ok = await api.patch(f"/api/books/{book_id}",
                         data={"title": "Нова назва", "author": "", "clear_author": "true",
                               "clear_pages": "true"}, headers=member)
    assert ok.status_code == 200, ok.text
    assert (ok.json()["book"]["title"], ok.json()["book"]["author"], ok.json()["book"]["pages"]) == (
        "Нова назва", None, None
    )
    # Another member cannot edit a book that is not on her shelf.
    assert (await api.patch(f"/api/books/{book_id}", data={"title": "Чужа"},
                            headers=olya)).status_code == 404
    # Once a club reading uses it, book details are the club's, not hers.
    await make_reading(maker, club.id, book_id)
    refused = await api.patch(f"/api/books/{book_id}", data={"title": "Ще одна"}, headers=member)
    assert refused.status_code == 403
    # But her own shelf fields are still hers.
    rating = await api.patch(f"/api/books/{book_id}",
                             data={"status": "read", "rating": "4"}, headers=member)
    assert rating.status_code == 200 and rating.json()["rating"] == 4


async def test_ambiguous_patch_fields_are_refused(api, member):
    r = await add(api, member)
    book_id = r.json()["book"]["id"]
    for data in (
        {"rating": "4", "clear_rating": "true"},
        {"finished_on": "2025-01-01", "clear_finished_on": "true"},
        {"author": "A", "clear_author": "true"},
        {"pages": "100", "clear_pages": "true"},
        {"status": "own", "rating": "4"},
        {"status": "reading", "finished_on": "2025-01-01"},
    ):
        assert (await api.patch(f"/api/books/{book_id}", data=data,
                                headers=member)).status_code == 422, data


# --- removing ------------------------------------------------------------------------------------


async def test_removing_a_personal_book_deletes_it_and_its_cover(api, member, maker, club):
    r = await api.post("/api/books", data={"title": "Моя"},
                       files={"cover": ("c.jpg", picture(), "image/jpeg")}, headers=member)
    book_id = r.json()["book"]["id"]
    assert (await api.delete(f"/api/books/{book_id}", headers=member)).status_code == 204
    assert await entries(maker) == []
    async with maker() as session:
        assert await session.get(Book, book_id) is None
    assert (await api.delete(f"/api/books/{book_id}", headers=member)).status_code == 404


async def test_removing_a_club_reading_book_keeps_the_book_for_the_club(
    api, member, olya, club, maker
):
    book = await make_book(maker, club.id, title="Клубна")
    await make_reading(maker, club.id, book.id)
    my_id = await member_id(maker)
    async with maker() as session:
        session.add(UserBook(club_id=club.id, user_id=my_id, book_id=book.id, status="reading"))
        await session.commit()
    assert (await api.delete(f"/api/books/{book.id}", headers=member)).status_code == 204
    async with maker() as session:
        assert await session.get(Book, book.id) is not None
    assert (await api.delete(f"/api/books/{book.id}", headers=olya)).status_code == 404


# --- sync with club readings ---------------------------------------------------------------------


async def test_joining_a_reading_puts_the_book_on_the_shelf_as_reading(
    api, member, club, maker
):
    book = await make_book(maker, club.id, pages=300)
    reading = await make_reading(maker, club.id, book.id)
    assert (await api.post(f"/api/readings/{reading.id}/join", headers=member)).status_code == 201
    (entry,) = await entries(maker)
    assert (entry.book_id, entry.status, entry.rating, entry.finished_on) == (
        book.id, "reading", None, None
    )
    page = await shelf(api, member)
    assert page["items"][0]["book"]["id"] == book.id
    assert page["items"][0]["can_edit"] is False  # belongs to a club reading


async def test_finishing_a_reading_marks_it_read_with_date_and_rating(
    api, member, club, maker
):
    book = await make_book(maker, club.id, pages=300)
    reading = await make_reading(maker, club.id, book.id)
    await api.post(f"/api/readings/{reading.id}/join", headers=member)
    r = await api.post(f"/api/readings/{reading.id}/finish", json={"rating": 5}, headers=member)
    assert r.status_code == 200, r.text
    (entry,) = await entries(maker)
    assert entry.status == "read" and entry.rating == 5
    assert entry.finished_on is not None
    finished = await api.get("/api/books/stats",
                             params={"from": "2000-01-01", "to": "2100-12-31"}, headers=member)
    assert finished.json()["books_read"] == 1 and finished.json()["pages_read"] == 300
    # Finishing again changes the rating but not the day.
    old_day = entry.finished_on
    await api.post(f"/api/readings/{reading.id}/finish", json={"rating": 4}, headers=member)
    (entry,) = await entries(maker)
    assert (entry.rating, entry.finished_on) == (4, old_day)


async def test_finishing_with_a_date_uses_the_clubs_clock(api, member, club, maker):
    book = await make_book(maker, club.id, pages=300)
    reading = await make_reading(maker, club.id, book.id)
    await api.post(f"/api/readings/{reading.id}/join", headers=member)
    r = await api.post(f"/api/readings/{reading.id}/finish", json={}, headers=member)
    assert r.status_code == 200
    (entry,) = await entries(maker)
    # Participation's finished_at is stored; the shelf day is its club-local date.
    async with maker() as session:
        participation = await session.scalar(select(Participation))
        expected = participation.finished_at.astimezone(ZoneInfo(club.timezone)).date()
    assert entry.finished_on == expected


async def test_joining_again_does_not_reset_a_read_entry(api, member, club, maker):
    book = await make_book(maker, club.id)
    reading = await make_reading(maker, club.id, book.id)
    await api.post(f"/api/readings/{reading.id}/join", headers=member)
    await api.post(f"/api/readings/{reading.id}/finish", json={"rating": 3}, headers=member)
    # The idempotent join on the same participation leaves the finished shelf entry alone.
    again = await api.post(f"/api/readings/{reading.id}/join", headers=member)
    assert again.status_code == 200
    (entry,) = await entries(maker)
    assert (entry.status, entry.rating) == ("read", 3)
