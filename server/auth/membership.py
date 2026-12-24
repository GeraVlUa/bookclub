"""Telegram's answer about one chat, used only when linking a club to a group.

App access and club rights come from `club_members` and `clubs.owner_id`; this module no longer
decides who may administer the app. It answers one narrow question: is this linked Telegram
account an administrator of the Telegram group a club wants to link?

One `getChatMember` call is cached for five minutes, keyed on `(tg_chat_id, tg_user_id)`. The
cache is keyed on the chat as well as the user, so one club's answer never reaches another.

Failure policy: any exception (Telegram unreachable, bot removed, timeout, anything unexpected)
means "not an admin" and is NOT cached. Closed is the only safe reading, and not caching keeps an
outage from outliving itself.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from aiogram.enums import ChatMemberStatus

from server.bot import bot as bot_module
from server.db.models import Club

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 300
TELEGRAM_TIMEOUT_SECONDS = 10


class Standing(Enum):
    NONE = "none"
    MEMBER = "member"
    ADMIN = "admin"


@dataclass(frozen=True)
class _Entry:
    standing: Standing
    expires_at: float


_cache: dict[tuple[int, int], _Entry] = {}
# Replaceable by tests so expiry does not need a five-minute sleep.
_clock: Callable[[], float] = time.monotonic


def clear_cache() -> None:
    _cache.clear()


def _standing_from_status(status: str, is_member: bool) -> Standing:
    if status in (ChatMemberStatus.CREATOR, ChatMemberStatus.ADMINISTRATOR):
        return Standing.ADMIN
    if status == ChatMemberStatus.MEMBER:
        return Standing.MEMBER
    if status == ChatMemberStatus.RESTRICTED and is_member:
        return Standing.MEMBER
    # left, kicked, a restricted user who is no longer in the chat, and any status Telegram
    # adds later: unknown means closed.
    return Standing.NONE


async def standing(club: Club, tg_user_id: int) -> Standing:
    key = (club.tg_chat_id, tg_user_id)
    now = _clock()
    hit = _cache.get(key)
    if hit is not None and hit.expires_at > now:
        return hit.standing
    try:
        async with asyncio.timeout(TELEGRAM_TIMEOUT_SECONDS):
            chat_member = await bot_module.get_bot().get_chat_member(club.tg_chat_id, tg_user_id)
        result = _standing_from_status(
            chat_member.status, getattr(chat_member, "is_member", True)
        )
    except Exception:
        # Deliberately broad: nothing here may become a 500 or, worse, admin rights.
        logger.warning(
            "getChatMember failed for chat %s; treating the user as outside the club",
            club.tg_chat_id,
            exc_info=True,
        )
        return Standing.NONE
    _cache[key] = _Entry(result, now + CACHE_TTL_SECONDS)
    return result


async def is_admin(club: Club, tg_user_id: int) -> bool:
    """Whether this Telegram account administers the linked chat, when Telegram says so."""
    return await standing(club, tg_user_id) is Standing.ADMIN
