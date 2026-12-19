"""The bot joins a group: the club is registered, once, and its language and time zone are set.

Handlers open their own sessions (they are not inside a FastAPI request), so the sessionmaker
the setup module resolves is pointed at the scratch database, the same way test_session
overrides the dependency. Telegram is the FakeSession: no test reaches the network.
"""

import asyncio

import pytest
from aiogram.methods import AnswerCallbackQuery, EditMessageText, GetChatMember
from sqlalchemy import func, select

from server.bot import bot as bot_module
from server.bot import setup as club_setup
from server.db.models import Club
from server.i18n import t
from tests.fake_telegram import bot_added_to_group, button_pressed

ADDER = 7
OTHER = 8


@pytest.fixture
async def db(maker):
    async with maker() as session:
        yield session


@pytest.fixture
def wired(maker, bot_session, env):
    """The setup handlers use the scratch database; getChatMember answers come from bot_session."""
    env.setattr(club_setup.db_session, "get_sessionmaker", lambda: maker)
    return bot_session


async def feed(update):
    await bot_module.dispatcher.feed_update(bot_module.get_bot(), update)


async def club_at(db, chat_id: int) -> Club | None:
    db.expire_all()
    return await db.scalar(select(Club).where(Club.tg_chat_id == chat_id))


def keyboard_codes(message) -> list[str]:
    return [b.callback_data for row in message.reply_markup.inline_keyboard for b in row]


async def test_being_added_by_an_admin_registers_the_club(wired, db):
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)
    await feed(bot_added_to_group(-100123, ADDER))
    club = await club_at(db, -100123)
    assert club is not None and club.locale == "en"  # English until she picks


async def test_being_added_by_a_non_admin_registers_nothing(wired, db):
    wired.chat_member("member", chat_id=-100124, user_id=ADDER)
    await feed(bot_added_to_group(-100124, ADDER))
    assert await club_at(db, -100124) is None
    assert wired.sent_messages == []
    # The premise: the adder really was asked about, so this is not an early return elsewhere.
    assert wired.get_chat_member_calls == 1


async def test_the_setup_message_offers_both_languages_and_a_timezone_prompt(wired, db):
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)
    await feed(bot_added_to_group(-100123, ADDER))
    codes = keyboard_codes(wired.sent_messages[-1])
    assert "setup:locale:en" in codes and "setup:locale:uk" in codes
    assert "setup:tz:Europe/Kyiv" in codes and "setup:tz:UTC" in codes
    assert wired.sent_messages[-1].chat_id == -100123


async def test_the_adder_language_code_only_preselects(wired, db):
    wired.chat_member("creator", chat_id=-100125, user_id=ADDER)
    await feed(bot_added_to_group(-100125, ADDER, language_code="uk"))
    assert (await club_at(db, -100125)).locale == "en"
    buttons = {
        b.callback_data: b.text
        for row in wired.sent_messages[-1].reply_markup.inline_keyboard
        for b in row
    }
    assert buttons["setup:locale:uk"] == t("en", "setup-suggested", label="Українська")
    assert buttons["setup:locale:en"] == "English"  # not marked


async def test_an_unsupported_adder_language_marks_nothing(wired, db):
    wired.chat_member("creator", chat_id=-100125, user_id=ADDER)
    await feed(bot_added_to_group(-100125, ADDER, language_code="de"))
    texts = [
        b.text for row in wired.sent_messages[-1].reply_markup.inline_keyboard for b in row
    ]
    assert not any("★" in text for text in texts)


async def test_the_title_is_stored_exactly_as_telegram_gives_it(wired, db):
    title = "📚" * 120 + " <b>*_[x](y)*</b> {$name} Пліткарський 💋"
    wired.chat_member("creator", chat_id=-100126, user_id=ADDER)
    await feed(bot_added_to_group(-100126, ADDER, title=title))
    assert (await club_at(db, -100126)).title == title
    assert len(wired.sent_messages) == 1  # and the setup message still went out


async def test_choosing_a_language_stores_it(wired, db):
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)
    await feed(bot_added_to_group(-100123, ADDER))
    await feed(button_pressed("setup:locale:uk", chat_id=-100123, by_user=ADDER))
    assert (await club_at(db, -100123)).locale == "uk"
    edited = [c for c in wired.calls if isinstance(c, EditMessageText)][-1]
    assert edited.text == t("uk", "setup-message", language="Українська", timezone="UTC")


async def test_choosing_a_timezone_stores_it(wired, db):
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)
    await feed(bot_added_to_group(-100123, ADDER))
    await feed(button_pressed("setup:tz:Europe/Kyiv", chat_id=-100123, by_user=ADDER))
    club = await club_at(db, -100123)
    assert club.timezone == "Europe/Kyiv" and club.locale == "en"


async def test_a_non_admin_cannot_change_the_club_language(wired, db, club):
    wired.chat_member("member", chat_id=club.tg_chat_id, user_id=OTHER)
    await feed(button_pressed("setup:locale:en", chat_id=club.tg_chat_id, by_user=OTHER))
    assert (await club_at(db, club.tg_chat_id)).locale == "uk"  # the fixture's club is uk
    # The premise: she was asked about and refused, rather than the callback never matching.
    assert wired.get_chat_member_calls == 1
    answer = [c for c in wired.calls if isinstance(c, AnswerCallbackQuery)][-1]
    assert answer.show_alert and answer.text == t("uk", "setup-admin-only")
    assert not any(isinstance(c, EditMessageText) for c in wired.calls)


async def test_a_non_admin_cannot_change_the_club_timezone(wired, db, club):
    wired.chat_member("member", chat_id=club.tg_chat_id, user_id=OTHER)
    await feed(button_pressed("setup:tz:Europe/Kyiv", chat_id=club.tg_chat_id, by_user=OTHER))
    assert (await club_at(db, club.tg_chat_id)).timezone == "UTC"
    assert wired.get_chat_member_calls == 1


async def test_an_unknown_language_or_timezone_is_ignored(wired, db, club):
    wired.chat_member("creator", chat_id=club.tg_chat_id, user_id=ADDER)
    for data in ("setup:locale:de", "setup:tz:Not/AZone", "setup:tz:../../etc/passwd", "setup:tz:"):
        await feed(button_pressed(data, chat_id=club.tg_chat_id, by_user=ADDER))
    after = await club_at(db, club.tg_chat_id)
    assert (after.locale, after.timezone) == ("uk", "UTC")
    # Rejected before the admin check ever ran: nothing here reached Telegram for rights.
    assert wired.get_chat_member_calls == 0


async def test_a_button_in_a_chat_with_no_club_does_nothing(wired, db):
    wired.chat_member("creator", user_id=ADDER)
    await feed(button_pressed("setup:locale:uk", chat_id=-999, by_user=ADDER))
    assert await db.scalar(select(func.count()).select_from(Club)) == 0


async def test_adding_the_bot_twice_does_not_duplicate_the_club(wired, db):
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)
    await feed(bot_added_to_group(-100123, ADDER))
    await feed(bot_added_to_group(-100123, ADDER, update_id=2))
    count = await db.scalar(select(func.count()).select_from(Club).where(Club.tg_chat_id == -100123))
    assert count == 1


async def test_two_deliveries_at_once_still_make_one_club(wired, db):
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)
    await asyncio.gather(
        *(feed(bot_added_to_group(-100123, ADDER, update_id=i)) for i in range(1, 6))
    )
    count = await db.scalar(select(func.count()).select_from(Club).where(Club.tg_chat_id == -100123))
    assert count == 1


async def test_re_adding_keeps_what_the_club_chose_and_refreshes_the_title(wired, db):
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)
    await feed(bot_added_to_group(-100123, ADDER, title="Old name"))
    await feed(button_pressed("setup:locale:uk", chat_id=-100123, by_user=ADDER))
    await feed(button_pressed("setup:tz:Europe/Kyiv", chat_id=-100123, by_user=ADDER))
    before = await club_at(db, -100123)

    # Removed, then added back after the group was renamed.
    await feed(bot_added_to_group(-100123, ADDER, title="New name", update_id=2))

    after = await club_at(db, -100123)
    assert (after.id, after.created_at) == (before.id, before.created_at)
    assert (after.locale, after.timezone) == ("uk", "Europe/Kyiv")
    assert after.title == "New name"
    # The re-add message speaks the club's language, not the default.
    assert wired.sent_messages[-1].text == t(
        "uk", "setup-message", language="Українська", timezone="Europe/Kyiv"
    )


async def test_being_promoted_in_a_group_is_not_a_join(wired, db):
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)
    await feed(bot_added_to_group(-100123, ADDER, old="member", new="administrator"))
    assert await club_at(db, -100123) is None
    assert wired.sent_messages == [] and wired.get_chat_member_calls == 0


async def test_a_private_chat_status_change_is_not_a_join(wired, db):
    wired.chat_member("creator", user_id=ADDER)
    await feed(bot_added_to_group(42, ADDER, chat_type="private"))
    assert wired.get_chat_member_calls == 0
    assert await db.scalar(select(func.count()).select_from(Club)) == 0


async def test_a_telegram_failure_while_checking_the_adder_is_not_swallowed(wired, db):
    # "Cannot ask" must not read as "not an admin": the update would be acknowledged and the club
    # never created. The error has to reach the webhook so it answers 5xx.
    wired.chat_member_error = RuntimeError("telegram unreachable")
    with pytest.raises(RuntimeError):
        await feed(bot_added_to_group(-100123, ADDER))
    assert await club_at(db, -100123) is None
    assert any(isinstance(c, GetChatMember) for c in wired.calls)


async def test_a_database_failure_is_not_swallowed(wired, env):
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)

    def broken():
        raise ConnectionError("database down")

    env.setattr(club_setup.db_session, "get_sessionmaker", broken)
    with pytest.raises(ConnectionError):
        await feed(bot_added_to_group(-100123, ADDER))


async def test_a_refused_setup_message_leaves_the_club_registered(wired, db, env):
    from aiogram.exceptions import TelegramForbiddenError
    from aiogram.methods import SendMessage

    original = wired.make_request

    async def refuse(bot, method, timeout=None):
        if isinstance(method, SendMessage):
            raise TelegramForbiddenError(method=method, message="Forbidden: no rights to send")
        return await original(bot, method, timeout)

    env.setattr(wired, "make_request", refuse)
    wired.chat_member("creator", chat_id=-100123, user_id=ADDER)
    await feed(bot_added_to_group(-100123, ADDER))
    assert await club_at(db, -100123) is not None
