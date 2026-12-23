"""Clubs: creation, joining by invite code, and the admin's settings and group link.

Creation is gated on `users.is_club_creator` (the gate exists but defaults open). Joining is
an invite code — a bearer capability behind the `startapp=join_<code>` link; no Telegram call
is involved. Linking a club to a group is an admin act on both sides: the caller must admin
the current club, the bot must be present in the target chat, and the caller must admin that
chat too (asked of Telegram). One chat maps to at most one club, enforced by the unique
constraint on `clubs.tg_chat_id`.
"""

import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import require_admin
from server.api.session import resolve_identity, session_payload
from server.auth.membership import is_admin
from server.bot import bot as bot_module
from server.config import Settings, get_settings
from server.db.models import ChatInstallation, Club, ClubUser, User
from server.db.queries.clubs import get_by_invite_code, get_club_by_chat
from server.db.queries.installations import active_installations
from server.db.queries.settings import timezone_exists
from server.db.queries.users import get_club_user, upsert_club_user, upsert_user
from server.db.session import get_session
from server.schemas.user import (
    ClubBrief,
    ClubOut,
    ClubPatch,
    ClubSettingsOut,
    CreateClubRequest,
    JoinClubRequest,
    JoinResponse,
    LinkChatRequest,
    LinkableChat,
    SessionResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["clubs"])

# ~95 bits of entropy from token_urlsafe(12): the invite code is a bearer capability, so it
# is long, unguessable, and never derived from the club id or the chat id.
INVITE_CODE_BYTES = 12


def _new_invite_code() -> str:
    return secrets.token_urlsafe(INVITE_CODE_BYTES)


async def _ensure_timezone(session: AsyncSession, value: str) -> None:
    """Refuse a zone that is not in the timezones dictionary, before anything is written."""
    if not await timezone_exists(session, value):
        raise HTTPException(status_code=422, detail="unknown time zone")


async def _invite_link(invite_code: str | None) -> str | None:
    """The shareable `startapp=join_<code>` link, or None when the bot username is unknown."""
    if not invite_code:
        return None
    try:
        username = (await bot_module.get_bot().me()).username
    except Exception:
        logger.warning("could not resolve the bot username for the invite link", exc_info=True)
        return None
    return (
        f"https://t.me/{username}/{get_settings().mini_app_name}?startapp=join_{invite_code}"
    )


async def _settings_out(
    session: AsyncSession, club: Club
) -> ClubSettingsOut:
    """The admin view: settings + invite code + the linked chat's title, when linked."""
    linked_chat_title = None
    if club.tg_chat_id is not None:
        linked_chat_title = await session.scalar(
            select(ChatInstallation.title).where(
                ChatInstallation.tg_chat_id == club.tg_chat_id,
                ChatInstallation.removed_at.is_(None),
            )
        )
    return ClubSettingsOut(
        id=club.id,
        title=club.title,
        locale=club.locale,
        timezone=club.timezone,
        invite_code=club.invite_code,
        invite_link=await _invite_link(club.invite_code),
        tg_chat_id=club.tg_chat_id,
        linked_chat_title=linked_chat_title,
    )


@router.post("/clubs", status_code=201, response_model=SessionResponse)
async def create_club(
    body: CreateClubRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SessionResponse:
    """Create a club. Gated on `users.is_club_creator`; the creator enters as its admin."""
    identity = resolve_identity(body.init_data, settings)
    await _ensure_timezone(session, body.timezone)
    user = await upsert_user(session, identity)
    if not user.is_club_creator:
        # The gate exists and is closed for her: refuse before writing anything.
        raise HTTPException(status_code=403, detail="club creation is not allowed for you")

    club = Club(
        # A club exists on its own; the group link is a later, deliberate admin act.
        tg_chat_id=None,
        title=body.title,
        locale=body.locale,
        timezone=body.timezone,
        invite_code=_new_invite_code(),
    )
    session.add(club)
    await session.flush()
    # The creator administers an unlinked club through the stored role — there is no chat
    # to ask Telegram about until one is linked.
    club_user = await upsert_club_user(session, club.id, user.id, role="admin")
    await session.commit()
    return await session_payload(settings, user, club, club_user, session)


@router.post("/clubs/join", response_model=JoinResponse)
async def join_club(
    body: JoinClubRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> JoinResponse:
    """Join a club by invite code. Idempotent: joining twice changes only `last_seen_at`."""
    identity = resolve_identity(body.init_data, settings)
    club = await get_by_invite_code(session, body.code.strip())
    if club is None:
        raise HTTPException(status_code=404, detail="invite code not recognised")
    user = await upsert_user(session, identity)
    await upsert_club_user(session, club.id, user.id)
    await session.commit()
    return JoinResponse(club=ClubOut.model_validate(club))


@router.get("/clubs/linkable-chats", response_model=list[LinkableChat])
async def linkable_chats(
    caller: tuple[User, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> list[LinkableChat]:
    """Chats the bot is present in AND the caller administers — the linking candidates.

    A mini app cannot enumerate the user's chats (no such Telegram API exists), so this is
    the closest possible answer: the chats the bot itself knows, filtered by Telegram's own
    admin answer for the caller. Chats already linked to another club are left out.
    """
    user, _club = caller
    out: list[LinkableChat] = []
    for installation in await active_installations(session):
        if await get_club_by_chat(session, installation.tg_chat_id) is not None:
            continue  # already linked to a club
        probe = Club(tg_chat_id=installation.tg_chat_id, title=installation.title)
        if await is_admin(probe, user.tg_user_id):
            out.append(
                LinkableChat(
                    tg_chat_id=installation.tg_chat_id, title=installation.title
                )
            )
    return out


@router.get("/clubs/current", response_model=ClubSettingsOut)
async def get_current_club(
    caller: tuple[User, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ClubSettingsOut:
    """The admin view of the current club: settings, invite code, link status.

    Admin-only because the invite code is a bearer capability: anyone who sees it can join.
    """
    _user, club = caller
    return await _settings_out(session, club)


@router.patch("/clubs/current", response_model=ClubSettingsOut)
async def update_current_club(
    body: ClubPatch,
    caller: tuple[User, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ClubSettingsOut:
    _user, club = caller
    if body.timezone is not None:
        await _ensure_timezone(session, body.timezone)
    if body.title is not None:
        club.title = body.title
    if body.locale is not None:
        club.locale = body.locale
    if body.timezone is not None:
        club.timezone = body.timezone
    await session.commit()
    return await _settings_out(session, club)


@router.patch("/clubs/current/link", response_model=ClubSettingsOut)
async def link_current_club(
    body: LinkChatRequest,
    caller: tuple[User, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ClubSettingsOut:
    """Link the club to a group (or unlink with null).

    Linking requires, in order: the bot present and active in that chat, the chat not already
    linked to another club, and the caller an admin of that chat (asked of Telegram). The
    club's own admin rights were checked by `require_admin`.
    """
    user, club = caller
    if body.tg_chat_id is None:
        club.tg_chat_id = None
        await session.commit()
        return await _settings_out(session, club)

    installation = await session.scalar(
        select(ChatInstallation).where(
            ChatInstallation.tg_chat_id == body.tg_chat_id,
            ChatInstallation.removed_at.is_(None),
        )
    )
    if installation is None:
        raise HTTPException(
            status_code=404,
            detail="the bot is not in that chat; add it to the group first",
        )
    holder = await get_club_by_chat(session, body.tg_chat_id)
    if holder is not None and holder.id != club.id:
        raise HTTPException(status_code=409, detail="that chat is already linked to a club")
    probe = Club(tg_chat_id=installation.tg_chat_id, title=installation.title)
    if not await is_admin(probe, user.tg_user_id):
        raise HTTPException(
            status_code=403, detail="you are not an admin of that chat"
        )
    club.tg_chat_id = installation.tg_chat_id
    await session.commit()
    return await _settings_out(session, club)
