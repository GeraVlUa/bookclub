"""Creating, correcting and cancelling readings, and announcing a new one in the group.

Every refusal test is paired with a success elsewhere in this file that sends the same request
without the one thing under test, so a refusal cannot be passing for some other reason."""

import logging

import httpx2
import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError
from aiogram.methods import SendMessage
from sqlalchemy import func, select

from server.api.session import issue_token
from server.config import get_settings
from server.db.models import Book, Club, Member, Reading
from server.db.queries.readings import club_readings
from tests.conftest import REQUIRED_ENV, sign_init_data

ADMIN_ID, MEMBER_ID = 42, 43

BASE = {
    "group_label": "Група А",
    "starts_on": "2027-01-06",
    "ends_on": "2027-02-03",
    "discussion_at": "2027-02-03T19:00:00+02:00",
}


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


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


async def sign_in(api, user_id: int) -> dict:
    raw = sign_init_data({"id": user_id, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])
    r = await api.post("/api/session", json={"init_data": raw})
    assert r.status_code == 200
    return bearer(r.json()["token"])


@pytest.fixture
async def admin(api, club, bot_session):
    bot_session.chat_member("administrator", chat_id=club.tg_chat_id, user_id=ADMIN_ID)
    return await sign_in(api, ADMIN_ID)


@pytest.fixture
async def member(api, club, bot_session):
    return await sign_in(api, MEMBER_ID)  # the default Telegram answer is a plain member


@pytest.fixture
async def other_club(maker, bot_session):
    """A second club with an administrator of its own, and her token."""
    async with maker() as session:
        row = Club(tg_chat_id=-1002, title="Another Club", locale="en")
        session.add(row)
        await session.flush()
        person = Member(club_id=row.id, tg_user_id=900, first_name="Zoe")
        session.add(person)
        await session.commit()
    bot_session.chat_member("administrator", chat_id=-1002, user_id=900)
    row.admin_headers = bearer(issue_token(get_settings(), person))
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
    from datetime import date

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
    creator = await db.get(Member, row.created_by)
    assert creator.tg_user_id == ADMIN_ID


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
async def test_a_backdated_reading_is_accepted_as_finished(api, admin, book, bot_session):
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
    # History is not news: importing a past reading must not post to the group.
    assert bot_session.sent_messages == []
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
    visible = (await db.scalars(club_readings(club.id))).all()
    assert [r.id for r in visible] == [other.json()["id"]]
    assert await count_readings(maker) == 2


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


async def test_an_admin_demoted_in_telegram_loses_the_rights_at_once(
    api, admin, reading, club, bot_session
):
    from server.auth import membership

    ok = await api.patch(
        f"/api/admin/readings/{reading.id}", json={"group_label": "x"}, headers=admin
    )
    assert ok.status_code == 200
    bot_session.chat_member("member", chat_id=club.tg_chat_id, user_id=ADMIN_ID)
    membership.clear_cache()  # stands in for the five minutes that make the cache expire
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


# --- announcing ----------------------------------------------------------------------------------


async def announce(api, admin, book, **extra):
    return await api.post(
        "/api/admin/readings", json={"book_id": book.id, **BASE, **extra}, headers=admin
    )


async def test_a_new_reading_is_announced_in_the_group_with_a_url_button(
    api, admin, book, club, bot_session, db
):
    r = await announce(api, admin, book)
    assert r.status_code == 201
    [sent] = bot_session.sent_messages
    assert sent.chat_id == club.tg_chat_id
    [[button]] = sent.reply_markup.inline_keyboard
    # web_app buttons work only in a private chat; in a group Telegram would not render one.
    assert button.web_app is None
    assert button.url == f"https://t.me/bookclub_test_bot/app?startapp=reading_{r.json()['id']}"
    row = await db.get(Reading, r.json()["id"])
    assert row.announce_message_id is not None
    assert r.json()["announced"] is True


async def test_the_mini_app_name_in_the_link_is_configurable(
    api, admin, book, bot_session, env
):
    env.setenv("MINI_APP_NAME", "club")
    get_settings.cache_clear()
    r = await announce(api, admin, book)
    [[button]] = bot_session.sent_messages[0].reply_markup.inline_keyboard
    assert button.url == f"https://t.me/bookclub_test_bot/club?startapp=reading_{r.json()['id']}"


async def test_the_announcement_speaks_the_clubs_language_not_the_admins(
    api, admin, book, club, bot_session, maker
):
    async with maker() as session:
        person = await session.scalar(select(Member).where(Member.tg_user_id == ADMIN_ID))
        person.locale = "en"  # she reads the app in English; the group reads Ukrainian
        await session.commit()
    assert club.locale == "uk"  # premise
    await announce(api, admin, book)
    [sent] = bot_session.sent_messages
    assert "Нове читання" in sent.text
    assert "New reading" not in sent.text
    assert "Відкрити" in sent.reply_markup.inline_keyboard[0][0].text


async def test_an_english_club_gets_an_english_announcement(
    api, other_club, foreign_book, bot_session
):
    r = await api.post(
        "/api/admin/readings",
        json={"book_id": foreign_book.id, **BASE},
        headers=other_club.admin_headers,
    )
    assert r.status_code == 201
    [sent] = bot_session.sent_messages
    assert sent.chat_id == -1002
    assert "New reading" in sent.text and "Нове читання" not in sent.text


HOSTILE_TITLES = [
    "<b>Bold</b> & <i>co</i> <script>alert(1)</script>",
    "*bold* _it_ `code` [link](https://evil.example) ~s~ ||spoiler||",
    "{ $x } { -term } {{ }} \\ \" '",
    "@everyone /start #tag https://example.com",
    "📚🔥💋" * 90,  # 270 emoji, none of them ASCII, well past any single line
]


@pytest.mark.parametrize("title", HOSTILE_TITLES)
async def test_a_title_reaches_the_group_verbatim_as_plain_text(
    api, admin, maker, club, bot_session, title
):
    book = await make_book(maker, club.id, title=title)
    r = await announce(api, admin, book, group_label="<i>А</i>")
    assert r.status_code == 201
    [sent] = bot_session.sent_messages
    assert title in sent.text
    assert "<i>А</i>" in sent.text
    # Plain text: Telegram is told not to interpret any markup in what was typed.
    assert sent.parse_mode is None
    assert sent.entities is None


async def test_the_announcement_names_the_book_author_window_and_discussion_in_club_time(
    api, admin, book, club, bot_session, maker
):
    async with maker() as session:
        row = await session.get(Club, club.id)
        row.timezone = "Europe/Kyiv"
        await session.commit()
    await announce(api, admin, book, discussion_at="2027-02-03T17:00:00+00:00")
    [sent] = bot_session.sent_messages
    for expected in ("Твоя вина", "М. Р.", "Група А", "2027-01-06", "2027-02-03", "19:00"):
        assert expected in sent.text, expected


async def test_an_announcement_without_group_author_or_discussion_still_reads_well(
    api, admin, maker, club, bot_session
):
    async with maker() as session:
        bare = Book(club_id=club.id, title="Без автора")
        session.add(bare)
        await session.commit()
    r = await api.post(
        "/api/admin/readings",
        json={"book_id": bare.id, "starts_on": "2027-01-06", "ends_on": "2027-02-03"},
        headers=admin,
    )
    assert r.status_code == 201
    [sent] = bot_session.sent_messages
    assert "Без автора" in sent.text and "None" not in sent.text and "{" not in sent.text


async def test_a_refusal_from_telegram_keeps_the_reading_and_says_it_was_not_announced(
    api, admin, book, bot_session, maker, caplog
):
    bot_session.send_message_error = TelegramForbiddenError(
        method=SendMessage(chat_id=1, text="x"), message="bot was kicked from the group chat"
    )
    with caplog.at_level(logging.ERROR):
        r = await announce(api, admin, book)
    assert r.status_code == 201
    assert r.json()["announced"] is False
    row = await fresh(maker, r.json()["id"])
    assert row is not None and row.announce_message_id is None
    # Loud: an admin must be able to find out why nothing appeared in the chat.
    assert any(
        rec.levelno == logging.ERROR and str(r.json()["id"]) in rec.getMessage()
        for rec in caplog.records
    )


async def test_a_bad_request_from_telegram_is_treated_like_a_refusal(
    api, admin, book, bot_session, maker
):
    bot_session.send_message_error = TelegramBadRequest(
        method=SendMessage(chat_id=1, text="x"), message="chat not found"
    )
    r = await announce(api, admin, book)
    assert r.status_code == 201 and r.json()["announced"] is False
    assert await count_readings(maker) == 1


async def test_an_outage_saves_nothing_so_the_admin_can_simply_try_again(
    api, admin, book, bot_session, maker
):
    bot_session.send_message_error = TelegramNetworkError(
        method=SendMessage(chat_id=1, text="x"), message="timeout"
    )
    r = await announce(api, admin, book)
    assert r.status_code == 502
    assert await count_readings(maker) == 0
    # Premise: once Telegram is back, the same request works and makes exactly one row.
    bot_session.send_message_error = None
    again = await announce(api, admin, book)
    assert again.status_code == 201
    assert await count_readings(maker) == 1
