"""Club setup: the bot is added to a group, the club comes into existence.

The adder must be a chat admin (asked of Telegram, never stored). The club is registered
before anything is said, and the setup message offers a language and a time zone. The adder's
own `language_code` only marks the suggested button: the language belongs to the club and is
written only by an admin pressing a button.

Failure policy: nothing here swallows a database or Telegram error on the registration path.
The webhook turns a handler exception into a 5xx so Telegram redelivers, and everything in
this module is safe to run twice for the same chat.
"""

import logging
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import ChatMemberUpdatedFilter, JOIN_TRANSITION
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    User,
)

from server.auth import membership
from server.db import session as db_session
from server.db.models import Club
from server.db.queries.clubs import (
    get_club_by_chat,
    register_club,
    set_club_locale,
    set_club_timezone,
)
from server.i18n import SUPPORTED, resolve_locale, t

logger = logging.getLogger(__name__)

router = Router(name="setup")

LOCALE_PREFIX = "setup:locale:"
TIMEZONE_PREFIX = "setup:tz:"

# Offered as buttons; the admin section edits it freely later.
TIMEZONES = (
    "Europe/Kyiv",
    "Europe/Warsaw",
    "Europe/Berlin",
    "Europe/London",
    "America/New_York",
    "UTC",
)

GROUP_TYPES = {"group", "supergroup"}
# An admin acting anonymously reaches us as this placeholder account (id 1087968824):
# ChatMemberUpdated has no sender_chat field, so `from` is all Telegram gives.
ANONYMOUS_ADMIN_USERNAME = "GroupAnonymousBot"
ADMIN_STATUSES = {ChatMemberStatus.CREATOR, ChatMemberStatus.ADMINISTRATOR}


def _suggested_locale(language_code: str | None) -> str | None:
    primary = (language_code or "").split("-")[0].lower()
    return primary if primary in SUPPORTED else None


def _keyboard(locale: str, suggested: str | None) -> InlineKeyboardMarkup:
    languages = []
    for code in SUPPORTED:
        label = t(locale, f"setup-language-{code}")
        if code == suggested:
            label = t(locale, "setup-suggested", label=label)
        languages.append(
            InlineKeyboardButton(text=label, callback_data=f"{LOCALE_PREFIX}{code}")
        )
    zones = [
        InlineKeyboardButton(text=zone, callback_data=f"{TIMEZONE_PREFIX}{zone}")
        for zone in TIMEZONES
    ]
    # Rows of two: labels get longer in other languages, so nothing assumes one line.
    rows = [languages] + [zones[i : i + 2] for i in range(0, len(zones), 2)]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _text(club: Club) -> str:
    locale = resolve_locale(None, club.locale)
    return t(
        locale,
        "setup-message",
        language=t(locale, f"setup-language-{locale}"),
        timezone=club.timezone,
    )


def _is_anonymous_admin(user: User) -> bool:
    # Only an admin can act anonymously, so the placeholder is itself proof of admin rights.
    # It is a real account that is not in the group: asking getChatMember about it would
    # answer "left" (or fail) and the club would silently never be created.
    return user.is_bot and user.username == ANONYMOUS_ADMIN_USERNAME


async def _adder_is_admin(event: ChatMemberUpdated, bot: Bot) -> bool:
    """Whether whoever added the bot may set the club up.

    Asked of Telegram directly, not through membership.is_admin: that helper answers "no" when
    Telegram cannot be reached, and here "no" means the club is never created and Telegram is
    told the update was handled. A transient failure (network, timeout) propagates so the
    webhook answers 5xx and Telegram redelivers. A definitive refusal (bad request, forbidden)
    would fail identically on every redelivery, so it counts as "no", loudly.
    """
    if _is_anonymous_admin(event.from_user):
        return True
    try:
        adder = await bot.get_chat_member(event.chat.id, event.from_user.id)
    except (TelegramBadRequest, TelegramForbiddenError):
        logger.error(
            "Chat %s: Telegram refused getChatMember for the adder; not registering the club",
            event.chat.id,
            exc_info=True,
        )
        return False
    return adder.status in ADMIN_STATUSES


async def _say_admin_needed(bot: Bot, chat_id: int) -> None:
    """The one visible symptom of a skipped registration. English until a club exists."""
    async with db_session.get_sessionmaker()() as session:
        club = await get_club_by_chat(session, chat_id)
    locale = resolve_locale(None, club.locale if club else None)
    try:
        await bot.send_message(chat_id, t(locale, "setup-admin-needed"))
    except (TelegramForbiddenError, TelegramBadRequest):
        logger.warning("Chat %s: could not post the admin-needed notice", chat_id, exc_info=True)


@router.my_chat_member(
    ChatMemberUpdatedFilter(JOIN_TRANSITION), F.chat.type.in_(GROUP_TYPES)
)
async def bot_added_to_group(event: ChatMemberUpdated, bot: Bot) -> None:
    # JOIN_TRANSITION is left/kicked -> member/administrator: a promotion of a bot that is
    # already in the group is not a join and must not post the setup message again.
    if not await _adder_is_admin(event, bot):
        logger.warning("Chat %s: the bot was added by someone who is not an admin", event.chat.id)
        await _say_admin_needed(bot, event.chat.id)
        return

    # The group's title is the club's name: stored exactly as Telegram gives it.
    title = event.chat.title or str(event.chat.id)
    async with db_session.get_sessionmaker()() as session:
        club = await register_club(session, event.chat.id, title)
        await session.commit()

    locale = resolve_locale(None, club.locale)
    try:
        await bot.send_message(
            event.chat.id,
            _text(club),
            reply_markup=_keyboard(locale, _suggested_locale(event.from_user.language_code)),
        )
    except (TelegramForbiddenError, TelegramBadRequest):
        # The club exists; the bot is just not allowed to speak (yet). Retrying cannot help.
        logger.warning("Club %s registered but the setup message was refused", club.id, exc_info=True)


async def _admin_club(query: CallbackQuery) -> Club | None:
    """The club of the chat the button sits in, if the presser may administer it.

    Answers the query itself when she may not, so the caller only handles the success case.
    """
    message = query.message
    club = None
    if message is not None:
        async with db_session.get_sessionmaker()() as session:
            club = await get_club_by_chat(session, message.chat.id)
    if club is None:
        await query.answer()
        return None
    if not await membership.is_admin(club, query.from_user.id):
        await query.answer(
            t(resolve_locale(None, club.locale), "setup-admin-only"), show_alert=True
        )
        return None
    return club


async def _refresh(query: CallbackQuery, club: Club) -> None:
    locale = resolve_locale(None, club.locale)
    # A message the bot can no longer reach (old or deleted) arrives as InaccessibleMessage,
    # which cannot be edited: confirm in the callback answer instead.
    if not isinstance(query.message, Message):
        language = t(locale, f"setup-language-{locale}")
        await query.answer(
            t(locale, "setup-saved", language=language, timezone=club.timezone), show_alert=True
        )
        return
    try:
        await query.message.edit_text(_text(club), reply_markup=_keyboard(locale, None))
    except TelegramBadRequest:
        # "message is not modified": she pressed the choice that was already in force.
        pass
    await query.answer()


@router.callback_query(F.data.startswith(LOCALE_PREFIX))
async def choose_locale(query: CallbackQuery) -> None:
    code = query.data.removeprefix(LOCALE_PREFIX)
    if code not in SUPPORTED:
        await query.answer()
        return
    club = await _admin_club(query)
    if club is None:
        return
    async with db_session.get_sessionmaker()() as session:
        club = await set_club_locale(session, club.id, code)
        await session.commit()
    await _refresh(query, club)


@router.callback_query(F.data.startswith(TIMEZONE_PREFIX))
async def choose_timezone(query: CallbackQuery) -> None:
    zone = query.data.removeprefix(TIMEZONE_PREFIX)
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        await query.answer()
        return
    club = await _admin_club(query)
    if club is None:
        return
    async with db_session.get_sessionmaker()() as session:
        club = await set_club_timezone(session, club.id, zone)
        await session.commit()
    await _refresh(query, club)
