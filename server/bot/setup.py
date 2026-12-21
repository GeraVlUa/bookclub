"""The bot's group lifecycle: installations are recorded, clubs are set up in the mini app.

Anyone may add the bot to a group. Adding records (or reactivates) the chat installation and
posts a short link to the app; it does not create a club or ask a language. Only a current
Telegram group admin can set the club up in the mini app. Removing the bot marks the
installation removed but keeps the club, its link and its history, so adding the bot back
reconnects the same club.

Failure policy: a database failure is never swallowed — the webhook answers 5xx so Telegram
redelivers, and every handler is safe to run twice. A refused notice is only logged: the
installation is already recorded.
"""

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import JOIN_TRANSITION, LEAVE_TRANSITION, ChatMemberUpdatedFilter
from aiogram.types import (
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from server.config import get_settings
from server.db import session as db_session
from server.db.models import Club
from server.db.queries.installations import mark_removed, record_installation
from server.i18n import resolve_locale, t

logger = logging.getLogger(__name__)

router = Router(name="setup")

GROUP_TYPES = {"group", "supergroup"}


def _app_url(username: str) -> str:
    return f"https://t.me/{username}/{get_settings().mini_app_name}"


@router.my_chat_member(
    ChatMemberUpdatedFilter(JOIN_TRANSITION), F.chat.type.in_(GROUP_TYPES)
)
async def bot_added_to_group(event: ChatMemberUpdated, bot: Bot) -> None:
    title = event.chat.title or str(event.chat.id)
    async with db_session.get_sessionmaker()() as session:
        installation = await record_installation(session, event.chat.id, title)
        club = (
            await session.get(Club, installation.club_id)
            if installation.club_id is not None
            else None
        )
        await session.commit()
    locale = resolve_locale(None, club.locale if club else None)
    try:
        username = (await bot.me()).username
        await bot.send_message(
            event.chat.id,
            t(locale, "bot-added-notice"),
            parse_mode=None,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text=t(locale, "start-open-app"),
                            url=_app_url(username),
                        )
                    ]
                ]
            ),
        )
    except (TelegramForbiddenError, TelegramBadRequest):
        logger.warning(
            "Chat %s: the installation was recorded but the app notice was refused",
            event.chat.id,
            exc_info=True,
        )


@router.my_chat_member(
    ChatMemberUpdatedFilter(LEAVE_TRANSITION), F.chat.type.in_(GROUP_TYPES)
)
async def bot_removed_from_group(event: ChatMemberUpdated) -> None:
    async with db_session.get_sessionmaker()() as session:
        await mark_removed(session, event.chat.id)
        await session.commit()
