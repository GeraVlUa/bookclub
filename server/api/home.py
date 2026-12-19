"""GET /api/home: what the member sees first.

Every reading of the club that is planned or active, each with her own position, the positions of
the others in her group, and the group's pace. Three queries however many readings there are
(readings with their books, participants, latest positions), plus one cached `getChatMember` per
distinct participant.

Groups are isolated: for a reading she has not joined, nothing about its participants is sent.
Cancelled readings are left out (cancelling is not deleting, but a cancelled reading is not
something to read), and so are finished ones, which are history. A participant who has left the
group keeps her rows and drops out of `others` and out of the pace: her presence is gone.
"""

import asyncio
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_member
from server.auth.membership import has_access
from server.db.models import Book, Club, Member
from server.db.queries.progress import current_positions_by_reading, participants
from server.db.queries.readings import home_readings
from server.db.session import get_session
from server.progress import to_page
from server.schemas.book import BookOut
from server.schemas.progress import HomeOut, HomeReading, MemberProgress, ProgressOut
from server.schemas.reading import ReadingOut

router = APIRouter(prefix="/api")


def _progress(pct: Decimal | None, book: Book) -> ProgressOut | None:
    return None if pct is None else ProgressOut(pct=pct, page=to_page(pct, book))


@router.get("/home", response_model=HomeOut)
async def home(
    caller: tuple[Member, Club] = Depends(current_member),
    session: AsyncSession = Depends(get_session),
) -> HomeOut:
    me, club = caller
    rows = (await session.execute(home_readings(club.id))).all()
    reading_ids = [reading.id for reading, _book, _cover in rows]
    people = await participants(session, club.id, reading_ids)
    positions = await current_positions_by_reading(session, club.id, reading_ids)

    # Only for readings she joined: nothing about another group's people is looked at.
    joined_ids = {rid for rid, member in people if member.id == me.id}
    others_by_reading: dict[int, list[Member]] = {rid: [] for rid in reading_ids}
    for rid, member in people:
        if rid in joined_ids and member.id != me.id:
            others_by_reading[rid].append(member)
    distinct = {m.id: m for members in others_by_reading.values() for m in members}
    ids = list(distinct)
    allowed = dict(
        zip(ids, await asyncio.gather(*(has_access(club, distinct[i].tg_user_id) for i in ids)))
    )

    readings: list[HomeReading] = []
    for reading, book, has_cover in rows:
        joined = reading.id in joined_ids
        here = positions[reading.id]
        present = [m for m in others_by_reading[reading.id] if allowed[m.id]]
        counted = [here[m.id] for m in present if m.id in here]
        if me.id in here:
            counted.append(here[me.id])
        pace = round(float(sum(counted) / len(counted)), 2) if counted else 0.0
        readings.append(
            HomeReading(
                reading=ReadingOut(
                    id=reading.id,
                    book_id=reading.book_id,
                    group_label=reading.group_label,
                    starts_on=reading.starts_on,
                    ends_on=reading.ends_on,
                    discussion_at=reading.discussion_at,
                    status=reading.status,
                    announced=reading.announce_message_id is not None,
                ),
                book=BookOut(
                    id=book.id,
                    title=book.title,
                    author=book.author,
                    pages=book.pages,
                    has_cover=has_cover,
                ),
                my_progress=_progress(here.get(me.id), book),
                others=[
                    MemberProgress(
                        id=m.id,
                        first_name=m.first_name,
                        username=m.username,
                        photo_url=m.photo_url,
                        progress=_progress(here.get(m.id), book),
                    )
                    for m in present
                ],
                pace_pct=pace,
                joined=joined,
            )
        )
    return HomeOut(readings=readings)
