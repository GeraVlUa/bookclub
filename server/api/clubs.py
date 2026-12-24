"""Clubs: creation, joining by invite code, settings, members and the group link.

Creation is open to any signed-in user; the creator becomes `clubs.owner_id`. Joining is an
invite code. Club rights come from `club_members.role` and ownership, not from Telegram.
Linking a club to a group still asks Telegram whether the caller's *linked* Telegram account
administers that group.
"""

import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import (
    Caller,
    current_account,
    require_permission,
)
from server.api.session import club_payload
from server.auth.membership import is_admin
from server.auth.permissions import (
    GROUP_LINK,
    MEMBERS_MANAGE,
    SETTINGS_MANAGE,
    SETTINGS_READ,
)
from server.bot import bot as bot_module
from server.config import get_settings
from server.db.models import ChatInstallation, Club, ClubMember, ExternalProvider, User
from server.db.queries.clubs import get_by_invite_code, get_club_by_chat
from server.db.queries.installations import active_installations
from server.db.queries.settings import timezone_exists
from server.db.queries.users import get_club_member, get_provider_for_user, upsert_club_member
from server.db.session import get_session
from server.schemas.user import (
    ClubMemberOut,
    ClubMemberPatch,
    ClubOut,
    ClubOwnerIn,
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


def _telegram_user_id(provider: ExternalProvider) -> int:
    """The numeric Telegram id; a malformed stored value is treated as no usable link."""
    try:
        return int(provider.ext_id)
    except ValueError:
        raise HTTPException(status_code=403, detail="link a Telegram account first") from None


async def _telegram_invite_link(invite_code: str | None) -> str | None:
    """The shareable `startapp=join_<code>` link, or None when the bot username is unknown."""
    if not invite_code:
        return None
    try:
        username = (await bot_module.get_bot().me()).username
    except Exception:
        logger.warning("could not resolve the bot username for the invite link", exc_info=True)
        return None
    return f"https://t.me/{username}/{get_settings().mini_app_name}?startapp=join_{invite_code}"


def _web_invite_link(invite_code: str | None) -> str | None:
    """The ordinary browser link, independent of the bot username."""
    if not invite_code:
        return None
    return f"{get_settings().public_url.rstrip('/')}/?join={invite_code}"


async def _settings_out(session: AsyncSession, club: Club) -> ClubSettingsOut:
    """The settings view: owner, invite links and the linked chat's title, when linked."""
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
        owner_id=club.owner_id,
        invite_code=club.invite_code,
        invite_link=await _telegram_invite_link(club.invite_code),
        web_invite_link=_web_invite_link(club.invite_code),
        tg_chat_id=club.tg_chat_id,
        linked_chat_title=linked_chat_title,
    )


@router.post("/clubs", status_code=201, response_model=SessionResponse)
async def create_club(
    body: CreateClubRequest,
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
) -> SessionResponse:
    """Create a club. Any signed-in user may; the creator enters as its owner."""
    await _ensure_timezone(session, body.timezone)
    club = Club(
        tg_chat_id=None,
        title=body.title,
        locale=body.locale,
        timezone=body.timezone,
        owner_id=user.id,
        invite_code=_new_invite_code(),
    )
    session.add(club)
    await session.flush()
    member = await upsert_club_member(session, club.id, user.id, role="owner")
    await session.commit()
    return await club_payload(session, user, club, member)


@router.post("/clubs/join", response_model=JoinResponse)
async def join_club(
    body: JoinClubRequest,
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
) -> JoinResponse:
    """Join a club by invite code. Idempotent: joining twice changes nothing but the request."""
    club = await get_by_invite_code(session, body.code.strip())
    if club is None:
        raise HTTPException(status_code=404, detail="invite code not recognised")
    await upsert_club_member(session, club.id, user.id)
    await session.commit()
    return JoinResponse(club=ClubOut.model_validate(club))


@router.get("/clubs/linkable-chats", response_model=list[LinkableChat])
async def linkable_chats(
    caller: Caller = Depends(require_permission(GROUP_LINK)),
    session: AsyncSession = Depends(get_session),
) -> list[LinkableChat]:
    """Chats the bot is present in AND the caller's linked Telegram account administers.

    A mini app cannot enumerate the user's chats, so this is the closest possible answer.
    Chats already linked to another club are left out.
    """
    telegram = await get_provider_for_user(session, caller.user.id, "telegram")
    if telegram is None:
        raise HTTPException(status_code=403, detail="link a Telegram account first")
    out: list[LinkableChat] = []
    for installation in await active_installations(session):
        if await get_club_by_chat(session, installation.tg_chat_id) is not None:
            continue  # already linked to a club
        probe = Club(tg_chat_id=installation.tg_chat_id, title=installation.title)
        if await is_admin(probe, _telegram_user_id(telegram)):
            out.append(
                LinkableChat(
                    tg_chat_id=installation.tg_chat_id, title=installation.title
                )
            )
    return out


@router.get("/clubs/current", response_model=ClubSettingsOut)
async def get_current_club(
    caller: Caller = Depends(require_permission(SETTINGS_READ)),
    session: AsyncSession = Depends(get_session),
) -> ClubSettingsOut:
    """The settings view, including the invite code: anyone who sees it can join."""
    return await _settings_out(session, caller.club)


@router.patch("/clubs/current", response_model=ClubSettingsOut)
async def update_current_club(
    body: ClubPatch,
    caller: Caller = Depends(require_permission(SETTINGS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> ClubSettingsOut:
    club = caller.club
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


@router.get("/clubs/current/members", response_model=list[ClubMemberOut])
async def club_members(
    caller: Caller = Depends(require_permission(MEMBERS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> list[ClubMemberOut]:
    rows = (
        await session.execute(
            select(ClubMember, User, ExternalProvider)
            .join(User, User.id == ClubMember.user_id)
            .outerjoin(
                ExternalProvider,
                (ExternalProvider.user_id == User.id)
                & (ExternalProvider.provider == "telegram"),
            )
            .where(ClubMember.club_id == caller.club.id)
            .order_by(ClubMember.created_at, ClubMember.user_id)
        )
    ).all()
    return [
        ClubMemberOut(
            user_id=user.id,
            first_name=user.first_name,
            last_name=user.last_name,
            username=telegram.username if telegram is not None else None,
            photo_url=telegram.photo_url if telegram is not None else None,
            role="owner" if caller.club.owner_id == user.id else member.role,  # type: ignore[arg-type]
        )
        for member, user, telegram in rows
    ]


@router.patch("/clubs/current/members/{user_id}", response_model=ClubMemberOut)
async def update_club_member(
    user_id: int,
    body: ClubMemberPatch,
    caller: Caller = Depends(require_permission(MEMBERS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> ClubMemberOut:
    """Change a member's role. Ownership is transferred separately."""
    if caller.club.owner_id == user_id:
        raise HTTPException(status_code=409, detail="transfer ownership first")
    member = await get_club_member(session, caller.club.id, user_id)
    if member is None:
        raise HTTPException(status_code=404, detail="no such member")
    member.role = body.role
    await session.commit()
    user = await session.get(User, user_id)
    assert user is not None
    telegram = await get_provider_for_user(session, user.id, "telegram")
    return ClubMemberOut(
        user_id=user.id,
        first_name=user.first_name,
        last_name=user.last_name,
        username=telegram.username if telegram is not None else None,
        photo_url=telegram.photo_url if telegram is not None else None,
        role=member.role,  # type: ignore[arg-type]
    )


@router.delete("/clubs/current/members/{user_id}", status_code=204)
async def remove_club_member(
    user_id: int,
    caller: Caller = Depends(require_permission(MEMBERS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Remove a member from the club. The owner cannot remove herself; transfer first."""
    if caller.club.owner_id == user_id:
        raise HTTPException(status_code=409, detail="the owner cannot leave; transfer ownership first")
    member = await get_club_member(session, caller.club.id, user_id)
    if member is None:
        raise HTTPException(status_code=404, detail="no such member")
    await session.delete(member)
    await session.commit()


@router.post("/clubs/current/ownership", response_model=SessionResponse)
async def transfer_ownership(
    body: ClubOwnerIn,
    caller: Caller = Depends(require_permission(MEMBERS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> SessionResponse:
    """Hand the club to another member. The previous owner stays as a moderator."""
    club = caller.club
    if club.owner_id == body.user_id:
        raise HTTPException(status_code=409, detail="that user already owns the club")
    new_owner = await get_club_member(session, club.id, body.user_id)
    if new_owner is None:
        raise HTTPException(status_code=404, detail="no such member")
    old_owner = await get_club_member(session, club.id, club.owner_id)
    if old_owner is not None:
        old_owner.role = "moderator"
    new_owner.role = "owner"
    club.owner_id = body.user_id
    await session.commit()
    user = await session.get(User, body.user_id)
    assert user is not None
    return await club_payload(session, user, club, new_owner)


@router.patch("/clubs/current/link", response_model=ClubSettingsOut)
async def link_current_club(
    body: LinkChatRequest,
    caller: Caller = Depends(require_permission(GROUP_LINK)),
    session: AsyncSession = Depends(get_session),
) -> ClubSettingsOut:
    """Link the club to a group (or unlink with null).

    Linking requires the bot present and active in that chat, the chat not already linked to
    another club, and the caller's linked Telegram account to be an admin of that chat.
    """
    club = caller.club
    if body.tg_chat_id is None:
        club.tg_chat_id = None
        await session.commit()
        return await _settings_out(session, club)

    telegram = await get_provider_for_user(session, caller.user.id, "telegram")
    if telegram is None:
        raise HTTPException(status_code=403, detail="link a Telegram account first")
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
    if not await is_admin(probe, _telegram_user_id(telegram)):
        raise HTTPException(
            status_code=403, detail="you are not an admin of that chat"
        )
    club.tg_chat_id = installation.tg_chat_id
    await session.commit()
    return await _settings_out(session, club)
