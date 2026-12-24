"""The bot in groups: silent in, silent out.

Adding the bot records the installation only — no message, no club, no language question.
Removing marks it removed but keeps the club's link and the row, so re-adding is silent and
instant. Announcements refuse cleanly when a club has no linked group.
"""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from server.bot.announce import NotLinkedError, announce_reading
from server.bot.bot import dispatcher
from server.db import session as db_session
from server.db.models import Book, ChatInstallation, Club, Reading, User
from server.db.queries.installations import active_installations
from tests.fake_telegram import FakeSession, bot_added_to_group, make_bot


@pytest.fixture
def wired(maker, env):
    """The setup handlers' database session points at the scratch test database.

    `maker` is listed first deliberately: it runs the migration fixture before `env` replaces
    DATABASE_URL with the placeholder the tests never connect to.
    """
    env.setattr(db_session, "get_sessionmaker", lambda: maker)
    return maker


async def installations(maker) -> list[ChatInstallation]:
    async with maker() as session:
        return list(
            (await session.scalars(select(ChatInstallation).order_by(ChatInstallation.id))).all()
        )


async def test_adding_the_bot_to_a_group_records_the_installation_silently(wired):
    session = FakeSession()
    bot = make_bot(session)
    await dispatcher.feed_update(bot, bot_added_to_group(-5001, title="Book Club"))
    (row,) = await installations(wired)
    assert (row.tg_chat_id, row.title) == (-5001, "Book Club")
    assert row.removed_at is None
    assert session.sent_messages == []


async def test_adding_the_bot_twice_keeps_one_row_and_refreshes_the_title(wired):
    bot = make_bot(FakeSession())
    await dispatcher.feed_update(bot, bot_added_to_group(-5001, title="Old Name"))
    await dispatcher.feed_update(bot, bot_added_to_group(-5001, title="New Name", update_id=2))
    (row,) = await installations(wired)
    assert row.title == "New Name"


async def test_a_private_chat_change_is_not_an_installation(wired):
    bot = make_bot(FakeSession())
    await dispatcher.feed_update(
        bot, bot_added_to_group(42, title="Private", chat_type="private")
    )
    assert await installations(wired) == []


async def test_removing_the_bot_marks_it_removed_but_keeps_the_row_and_silently_says_nothing(wired):
    session = FakeSession()
    bot = make_bot(session)
    await dispatcher.feed_update(bot, bot_added_to_group(-5001, title="Book Club"))
    await dispatcher.feed_update(
        bot, bot_added_to_group(-5001, title="Book Club", old="member", new="left", update_id=2)
    )
    (row,) = await installations(wired)
    assert row.removed_at is not None
    assert session.sent_messages == []
    async with wired() as s:
        assert await active_installations(s) == []


async def test_removing_the_bot_keeps_a_clubs_link_and_re_adding_restores_it(wired):
    async with wired() as session:
        owner = User(first_name="Owner")
        session.add(owner)
        await session.flush()
        club = Club(
            tg_chat_id=-5001, title="Linked", locale="en", invite_code="linked-code",
            owner_id=owner.id,
        )
        session.add(club)
        await session.commit()
        club_id = club.id
    bot = make_bot(FakeSession())
    await dispatcher.feed_update(bot, bot_added_to_group(-5001, title="Group"))
    await dispatcher.feed_update(
        bot, bot_added_to_group(-5001, title="Group", old="member", new="left", update_id=2)
    )
    async with wired() as session:
        assert (await session.get(Club, club_id)).tg_chat_id == -5001
    # Re-adding is silent and reactivates the same row with the new title.
    await dispatcher.feed_update(
        bot,
        bot_added_to_group(-5001, title="Group Renamed", old="left", new="member", update_id=3),
    )
    (row,) = await installations(wired)
    assert row.removed_at is None
    assert row.title == "Group Renamed"
    async with wired() as session:
        assert [r.tg_chat_id for r in await active_installations(session)] == [-5001]
        assert (await session.get(Club, club_id)).tg_chat_id == -5001


async def test_announcing_on_an_unlinked_club_is_a_clear_refusal(bot_session):
    club = Club(id=1, tg_chat_id=None, title="Unlinked", locale="en", invite_code="x")
    book = Book(id=2, club_id=1, title="Твоя вина", author="М. Р.")
    reading = Reading(
        id=3,
        club_id=1,
        book_id=2,
        starts_on=date(2027, 1, 6),
        ends_on=date(2027, 2, 3),
        discussion_at=datetime(2027, 2, 3, 17, 0, tzinfo=timezone.utc),
    )
    with pytest.raises(NotLinkedError):
        await announce_reading(club, book, reading)
    assert bot_session.sent_messages == []
