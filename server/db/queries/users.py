from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from server.auth.init_data import TelegramUser
from server.db.models import ClubUser, User


async def upsert_user(session: AsyncSession, tg_user: TelegramUser) -> User:
    """Create the global user on first sight, refresh her Telegram profile later.

    Two first opens can arrive together; a single `INSERT ... ON CONFLICT DO UPDATE` makes the
    loser wait for the winner and update it instead of hitting the unique constraint. The caller
    commits.
    """
    refreshed = {
        "first_name": tg_user.first_name,
        "username": tg_user.username,
        "photo_url": tg_user.photo_url,
    }
    statement = (
        insert(User)
        .values(tg_user_id=tg_user.id, **refreshed)
        .on_conflict_do_update(index_elements=["tg_user_id"], set_=refreshed)
        .returning(User)
        # The row may already be in the session's identity map with older values.
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one()


async def upsert_club_user(session: AsyncSession, club_id: int, user_id: int) -> ClubUser:
    """Mark that `user_id` opened this club, updating only `last_seen_at`.

    `locale` is the member's own choice and `role` is untouched here. The caller commits.
    """
    statement = (
        insert(ClubUser)
        .values(club_id=club_id, user_id=user_id, last_seen_at=func.now())
        .on_conflict_do_update(
            index_elements=["club_id", "user_id"], set_={"last_seen_at": func.now()}
        )
        .returning(ClubUser)
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one()
