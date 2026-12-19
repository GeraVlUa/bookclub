from decimal import Decimal

from pydantic import BaseModel

from server.schemas.book import BookOut
from server.schemas.reading import ReadingOut


class ProgressOut(BaseModel):
    """The interface always says pages; `page` is null only for a book with no page count."""

    pct: Decimal
    page: int | None


class MemberProgress(BaseModel):
    id: int
    first_name: str
    username: str | None
    photo_url: str | None
    # Null for someone who joined and has not logged anything yet.
    progress: ProgressOut | None


class HomeReading(BaseModel):
    reading: ReadingOut
    book: BookOut
    # Null when she has not logged a position (or has not joined).
    my_progress: ProgressOut | None
    # Participants of this reading other than her, who are still in the group. Always empty for a
    # reading she has not joined: another group's progress is not hers to see.
    others: list[MemberProgress]
    # Mean current position, in percent, of the participants still in the group; 0 for none.
    pace_pct: float
    joined: bool


class HomeOut(BaseModel):
    readings: list[HomeReading]
