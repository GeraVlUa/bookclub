"""POST /api/admin/readings, PATCH and DELETE /api/admin/readings/{id}.

Every lookup is scoped to the caller's club, so another club's book or reading is "no such
book" / "no such reading", exactly like one that does not exist.

Failure policy for the announcement made on creation (see `server.bot.announce`), following
the house rule of `server.bot.setup`:

* Telegram **refuses** (bad request, forbidden: the bot was removed or demoted, the chat is
  gone). Retrying would fail the same way and the admin has just typed in a reading, so the
  row is kept, `announced` is false and the refusal is logged at ERROR. Stage 4's re-announce
  endpoint is what sends it later.
* Telegram is **unreachable or erroring** (network, timeout, flood control). Nothing is
  saved and the answer is 502: the same request can simply be sent again, and cannot leave
  a duplicate row behind. (A timeout after Telegram did deliver would duplicate the
  announcement; the cost of that is one extra chat message.)
"""

import logging

from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.admin import BoundedRoute
from server.api.deps import require_admin
from server.bot.announce import announce_reading
from server.db.models import Book, Club, Member, Reading
from server.db.queries.readings import get_club_reading
from server.db.session import get_session
from server.schemas.reading import ReadingIn, ReadingOut, ReadingPatch

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", route_class=BoundedRoute)


def _out(reading: Reading) -> ReadingOut:
    return ReadingOut(
        id=reading.id,
        book_id=reading.book_id,
        group_label=reading.group_label,
        starts_on=reading.starts_on,
        ends_on=reading.ends_on,
        discussion_at=reading.discussion_at,
        status=reading.status,
        announced=reading.announce_message_id is not None,
    )


async def _announce(session: AsyncSession, club: Club, book: Book, reading: Reading) -> None:
    club_id = club.id  # read before any rollback expires the instance
    try:
        reading.announce_message_id = await announce_reading(club, book, reading)
    except (TelegramBadRequest, TelegramForbiddenError):
        logger.error(
            "Club %s: Telegram refused the announcement of reading %s; the reading is saved "
            "but the group has not been told",
            club.id,
            reading.id,
            exc_info=True,
        )
    except TelegramAPIError:
        await session.rollback()
        logger.warning("Club %s: Telegram is unreachable; reading not saved", club_id, exc_info=True)
        raise HTTPException(
            status_code=502, detail="could not reach Telegram; nothing was saved, try again"
        ) from None


@router.post("/readings", status_code=201, response_model=ReadingOut)
async def create_reading(
    body: ReadingIn,
    caller: tuple[Member, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ReadingOut:
    member, club = caller
    book = await session.get(Book, body.book_id)
    if book is None or book.club_id != club.id:
        raise HTTPException(status_code=404, detail="no such book")
    reading = Reading(
        club_id=club.id,
        book_id=book.id,
        group_label=body.group_label,
        starts_on=body.starts_on,
        ends_on=body.ends_on,
        discussion_at=body.discussion_at,
        status=body.status,
        created_by=member.id,
    )
    session.add(reading)
    await session.flush()  # the announcement's link carries the id
    # A past reading imported as history is not news.
    if reading.status == "planned":
        await _announce(session, club, book, reading)
    await session.commit()
    return _out(reading)


@router.patch("/readings/{reading_id}", response_model=ReadingOut)
async def update_reading(
    reading_id: int,
    body: ReadingPatch,
    caller: tuple[Member, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ReadingOut:
    _member, club = caller
    reading = await get_club_reading(session, club.id, reading_id)
    if reading is None:
        raise HTTPException(status_code=404, detail="no such reading")
    if reading.status == "cancelled":
        raise HTTPException(status_code=409, detail="a cancelled reading cannot be changed")
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    starts_on = changes.get("starts_on", reading.starts_on)
    ends_on = changes.get("ends_on", reading.ends_on)
    if starts_on is not None and ends_on is not None and ends_on < starts_on:
        raise HTTPException(status_code=422, detail="ends_on must not be before starts_on")
    for name, value in changes.items():
        setattr(reading, name, value)
    await session.commit()
    return _out(reading)


@router.delete("/readings/{reading_id}", response_model=ReadingOut)
async def cancel_reading(
    reading_id: int,
    caller: tuple[Member, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ReadingOut:
    """Cancelling is not deleting: the row, and whatever hangs off it, stays."""
    _member, club = caller
    reading = await get_club_reading(session, club.id, reading_id)
    if reading is None:
        raise HTTPException(status_code=404, detail="no such reading")
    reading.status = "cancelled"
    await session.commit()
    return _out(reading)
