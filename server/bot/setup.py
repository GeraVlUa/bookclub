"""The bot's group lifecycle: silent in, silent out.

Anyone may add the bot to a group. Adding records (or reactivates) the chat installation —
that is all: no message, no club, no language question. The bot's entry point is the private
chat; a group is where announcements go and where a club can be linked later, from the chats
the bot is present in (see `GET /api/clubs/linkable-chats`).

Removing the bot marks the installation removed. Nothing else happens: a club linked to that
chat keeps its link (announcements pause until the bot is back), and re-adding is silent and
instant.

Failure policy: a database failure is never swallowed — the webhook answers 5xx so Telegram
redelivers, and every handler here is safe to run twice for the same chat.
"""

import logging

from aiogram import Bot, F, Router
from aiogram.filters import JOIN_TRANSITION, LEAVE_TRANSITION, ChatMemberUpdatedFilter
from aiogram.types import ChatMemberUpdated

from server.db import session as db_session
from server.db.queries.installations import mark_removed, record_installation

logger = logging.getLogger(__name__)

router = Router(name="setup")

GROUP_TYPES = {"group", "supergroup"}


@router.my_chat_member(
    ChatMemberUpdatedFilter(JOIN_TRANSITION), F.chat.type.in_(GROUP_TYPES)
)
async def bot_added_to_group(event: ChatMemberUpdated, bot: Bot) -> None:
    title = event.chat.title or str(event.chat.id)
    async with db_session.get_sessionmaker()() as session:
        await record_installation(session, event.chat.id, title)
        await session.commit()


@router.my_chat_member(
    ChatMemberUpdatedFilter(LEAVE_TRANSITION), F.chat.type.in_(GROUP_TYPES)
)
async def bot_removed_from_group(event: ChatMemberUpdated) -> None:
    async with db_session.get_sessionmaker()() as session:
        await mark_removed(session, event.chat.id)
        await session.commit()
