"""GET /api/home: what the member sees first.

Every reading of the club that is planned or active, each with her own position, the positions of
the others in her group, and the group's pace. Pure database work: three queries however many
readings or participants there are, and no Telegram call beyond the caller's own access check.

Groups are isolated: for a reading she has not joined, nothing about its participants is sent, and
`pace_pct` is null rather than 0 (zero would claim nobody there has started). Cancelled readings
are left out (cancelling is not deleting, but a cancelled reading is not something to read), and so
are finished ones, which are history.

Known limitation, deliberate: every participant is listed and counted in the pace, including one
who has since left the Telegram group, until the round ends. Filtering them would need one
getChatMember per participant per load, and a lookup that fails (a timeout, a flood limit) cannot
be told from a departure: the pace would silently move whenever Telegram hiccuped. A stale average
for at most one round is the cheaper error. Her own departure is caught where it belongs, on her
own request (`current_user`).
"""

from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_user
from server.db.models import Book, Club, User
from server.db.queries.progress import current_positions_by_reading, participants
from server.db.queries.readings import home_readings
from server.db.queries.settings import display_name_overrides
from server.db.session import get_session
from server.progress import to_page
from server.schemas.book import BookOut
from server.schemas.progress import HomeOut, HomeReading, MemberProgress, ProgressOut
from server.schemas.reading import ReadingOut

router = APIRouter(tags=["home"])


def _pace(positions: dict[int, Decimal], members: list[User]) -> Decimal:
    """Exact mean of the current positions of those who have one; 0.00 when nobody has."""
    counted = [positions[m.id] for m in members if m.id in positions]
    if not counted:
        return Decimal("0.00")
    return (sum(counted) / len(counted)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _progress(pct: Decimal | None, book: Book) -> ProgressOut | None:
    return None if pct is None else ProgressOut(pct=pct, page=to_page(pct, book))


@router.get("/home", response_model=HomeOut)
async def home(
        caller: tuple[User, Club] = Depends(current_user),
        session: AsyncSession = Depends(get_session),
) -> HomeOut:
    me, club = caller
    rows = (await session.execute(home_readings(club.id))).all()
    reading_ids = [reading.id for reading, _book, _cover in rows]
    people = await participants(session, club.id, reading_ids)
    positions = await current_positions_by_reading(session, club.id, reading_ids)
    names = await display_name_overrides(session, list({member.id for _rid, member in people}))

    # Only for readings she joined: nothing about another group's people is looked at.
    joined_ids = {rid for rid, member in people if member.id == me.id}
    others_by_reading: dict[int, list[User]] = {rid: [] for rid in reading_ids}
    for rid, member in people:
        if rid in joined_ids and member.id != me.id:
            others_by_reading[rid].append(member)

    readings: list[HomeReading] = []
    for reading, book, has_cover in rows:
        joined = reading.id in joined_ids
        here = positions[reading.id]
        present = others_by_reading[reading.id]
        pace = _pace(here, [me, *present]) if joined else None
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
                        display_name=names.get(m.id, m.first_name),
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
