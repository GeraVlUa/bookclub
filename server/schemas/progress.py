from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from server.schemas.book import BookOut
from server.schemas.reading import ReadingOut


class ProgressIn(BaseModel):
    """What she typed: a page, or a percentage. Never negative; a value past the end of
    the book is accepted and means the end."""

    value: Decimal = Field(ge=0, max_digits=12)
    # Minutes are in the database enum but not offered: a book carries no duration to convert them with.
    unit: Literal["page", "percent"]


class ProgressOut(BaseModel):
    """The interface always says pages; `page` is null only for a book with no page count."""

    pct: Decimal
    page: int | None


class MemberProgress(BaseModel):
    id: int
    first_name: str
    last_name: str | None = None
    username: str | None
    photo_url: str | None
    # Null for someone who joined and has not logged anything yet.
    progress: ProgressOut | None


class HomeReading(BaseModel):
    reading: ReadingOut
    book: BookOut
    # Null when she has not logged a position (or has not joined).
    my_progress: ProgressOut | None
    # Participants of this reading other than her. Always empty for a
    # reading she has not joined: another group's progress is not hers to see.
    others: list[MemberProgress]
    # Exact mean current position of the participants who have one, in percent, as a decimal
    # string like `pct`. "0.00" when she joined and nobody has logged anything; null when she
    # has not joined (a number would leak the other group's progress, and 0 would be a lie).
    pace_pct: Decimal | None
    joined: bool


class HomeOut(BaseModel):
    readings: list[HomeReading]
