"""Who may administer a club, and (for linked clubs) who the Telegram standing says they are.

Admin rights for a club linked to a group come from Telegram (design doc, decision 1): promote
someone in the group chat and she is an admin here within five minutes, remove her and the
rights are gone just as fast. App ACCESS no longer comes from here: a `club_users` row (an
invite link, or having been added by the club) is what lets someone into the club.

A club with NO linked group has no Telegram source of rights, so `is_admin_of` falls back to
the stored `club_users.role` — the one place the stored role influences auth, and only for
unlinked clubs. The club creator enters as 'admin' at creation, which is what makes an
unlinked club administrable at all.

One `getChatMember` call answers both questions, and its answer is cached for five minutes,
keyed on `(tg_chat_id, tg_user_id)`. The chat id is what identifies a club to Telegram, so the
key carries the club as well as the user: a cache keyed on the user alone would hand one club's
admin rights to another.

Failure policy (decided deliberately, because these paths matter more than the happy one):
  - `creator` / `administrator`            -> admin, has access
  - `member` / `restricted` (still inside) -> ordinary member, has access
  - `left` / `kicked`, or `restricted` with `is_member` false -> no access at all
  - any exception (Telegram unreachable, bot removed from the chat or not allowed to ask,
    timeout, anything unexpected)           -> no access and not an admin, and the failure is
    NOT cached. Closed is the only safe reading, since any Telegram user can open the mini app;
    not caching keeps an outage from outliving itself: the next request asks Telegram again.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from aiogram.enums import ChatMemberStatus

from server.bot import bot as bot_module
from server.db.models import Club, ClubUser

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
    return await standing(club, tg_user_id) is Standing.ADMIN


async def has_access(club: Club, tg_user_id: int) -> bool:
    return await standing(club, tg_user_id) is not Standing.NONE



async def is_admin_of(
    club: Club, club_user: ClubUser | None, tg_user_id: int
) -> bool:
    """Whether `tg_user_id` administers `club`.

    Linked club  -> Telegram `getChatMember`, as always (failures stay closed: not an admin).
    Unlinked club -> the stored `club_users.role == 'admin'`; there is no chat to ask.
    """
    if club.tg_chat_id is None:
        return club_user is not None and club_user.role == "admin"
    return await is_admin(club, tg_user_id)
