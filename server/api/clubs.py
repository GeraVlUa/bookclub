"""Creating a club from a pending chat, and reading or changing the current club's settings.

Creation and settings changes are for Telegram group admins only; `require_admin` and the
explicit `is_admin` check below ask Telegram, never the stored role.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_user, require_admin
from server.api.session import resolve_identity, session_payload
from server.auth.membership import is_admin
from server.config import Settings, get_settings
from server.db.models import ChatInstallation, Club, ClubUser, User
from server.db.queries.users import upsert_club_user, upsert_user
from server.db.session import get_session
from server.schemas.user import ClubOut, ClubPatch, CreateClubRequest, SessionResponse

router = APIRouter(tags=["clubs"])


@router.post("/clubs", status_code=201, response_model=SessionResponse)
async def create_club(
    body: CreateClubRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SessionResponse:
    identity = resolve_identity(body.init_data, settings)
    installation = await session.get(ChatInstallation, body.installation_id)
    if installation is None or installation.removed_at is not None:
        raise HTTPException(status_code=404, detail="chat installation not found")
    if installation.club_id is not None:
        raise HTTPException(status_code=409, detail="this chat already has a club")
    chat_id = installation.tg_chat_id
    if not await is_admin(Club(tg_chat_id=chat_id), identity.id):
        raise HTTPException(status_code=403, detail="admin rights required")

    # Re-open the transaction and lock the pending installation: two admins creating at the
    # same time must not make two clubs for one chat.
    await session.rollback()
    async with session.begin():
        locked = await session.scalar(
            select(ChatInstallation)
            .where(ChatInstallation.id == body.installation_id)
            .with_for_update()
        )
        if locked is None or locked.removed_at is not None:
            raise HTTPException(status_code=404, detail="chat installation not found")
        if locked.club_id is not None:
            raise HTTPException(status_code=409, detail="this chat already has a club")
        club = Club(
            tg_chat_id=locked.tg_chat_id,
            title=body.title,
            locale=body.locale,
            timezone=body.timezone,
        )
        session.add(club)
        await session.flush()
        locked.club_id = club.id
        user = await upsert_user(session, identity)
        club_user = await upsert_club_user(session, club.id, user.id)
    return await session_payload(settings, user, club, club_user)


@router.get("/clubs/current", response_model=ClubOut)
async def get_current_club(
    caller: tuple[User, Club] = Depends(current_user),
) -> ClubOut:
    _user, club = caller
    return ClubOut.model_validate(club)


@router.patch("/clubs/current", response_model=ClubOut)
async def update_current_club(
    body: ClubPatch,
    caller: tuple[User, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ClubOut:
    _user, club = caller
    if body.title is not None:
        club.title = body.title
    if body.locale is not None:
        club.locale = body.locale
    if body.timezone is not None:
        club.timezone = body.timezone
    await session.commit()
    return ClubOut.model_validate(club)
