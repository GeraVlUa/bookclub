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
        "language_code": tg_user.language_code,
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


async def upsert_club_user(
    session: AsyncSession, club_id: int, user_id: int, role: str | None = None
) -> ClubUser:
    """Make `user_id` a member of `club_id`, refreshing `last_seen_at`.

    Idempotent: an existing membership keeps its `locale` and `role` — `role` is only ever set
    on the way IN (the club creator enters as 'admin'), never changed by a later open. The
    caller commits.
    """
    values = {"club_id": club_id, "user_id": user_id, "last_seen_at": func.now()}
    if role is not None:
        values["role"] = role
    statement = (
        insert(ClubUser)
        .values(**values)
        .on_conflict_do_update(
            index_elements=["club_id", "user_id"], set_={"last_seen_at": func.now()}
        )
        .returning(ClubUser)
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one()


async def get_club_user(
    session: AsyncSession, club_id: int, user_id: int
) -> ClubUser | None:
    """The membership row, or None when the user is not a member of the club."""
    return await session.get(ClubUser, (club_id, user_id))
