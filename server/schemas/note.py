"""Notes: thoughts anchored to a book, with page/percent positions and privacy.

The server decides what is visible: a response never carries a hidden note's body, author
or id. Page and percent are both stored: `raw_value`/`raw_unit` keep what she typed, and
`pct` is the canonical position the spoiler rule compares against.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from server.schemas.book import BookOut
from server.schemas.reading import ReadingOut

NoteBody = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]
NoteUnit = Literal["page", "percent"]
ShelfStatusOut = Literal["read", "reading", "own"]


def _validate_anchor(unit: NoteUnit, value: Decimal) -> None:
    if value < 0:
        raise ValueError("value must not be negative")
    if unit == "page":
        if value != value.to_integral_value():
            raise ValueError("page must be a whole number")
    elif value > 100:
        raise ValueError("percent must be between 0 and 100")


class NoteCreate(BaseModel):
    """One new thought: its position, text and whether it is only for herself."""

    model_config = ConfigDict(extra="forbid")

    unit: NoteUnit
    value: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    body: NoteBody
    is_private: bool = False

    @model_validator(mode="after")
    def anchor_is_valid(self) -> Self:
        _validate_anchor(self.unit, self.value)
        return self


class NotePatch(BaseModel):
    """What she changed. The anchor moves only when both `unit` and `value` are sent."""

    model_config = ConfigDict(extra="forbid")

    body: NoteBody | None = None
    is_private: bool | None = None
    unit: NoteUnit | None = None
    value: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)

    @model_validator(mode="after")
    def anchor_pair_is_complete(self) -> Self:
        if (self.unit is None) != (self.value is None):
            raise ValueError("give unit and value together")
        if self.unit is not None and self.value is not None:
            _validate_anchor(self.unit, self.value)
        return self


class NoteAuthorOut(BaseModel):
    id: int
    first_name: str
    last_name: str | None = None
    photo_url: str | None


class NoteAnchorOut(BaseModel):
    # What she typed, kept exactly (a page, or a percent with up to two decimals).
    unit: NoteUnit
    value: Decimal
    # Canonical position 0..100 used by the spoiler rule.
    pct: Decimal
    # The approximate page for a percent anchor, or the page itself; null without page count.
    page: int | None


class NoteOut(BaseModel):
    id: int
    author: NoteAuthorOut
    anchor: NoteAnchorOut
    body: str
    is_private: bool
    is_mine: bool
    created_at: datetime
    updated_at: datetime


class NotesOut(BaseModel):
    """Only notes this caller may see; hidden notes are never part of this response."""

    items: list[NoteOut]


class LockedNotesOut(BaseModel):
    """The spoiler placeholder: how many others are ahead, and where — never their text."""

    count: int
    # Present only when count > 0.
    from_pct: Decimal | None = None
    to_pct: Decimal | None = None
    from_page: int | None = None
    to_page: int | None = None


class CurrentNoteContext(BaseModel):
    reading: ReadingOut
    book: BookOut


class ShelfNoteContext(BaseModel):
    book: BookOut
    status: ShelfStatusOut


class NotesContextsOut(BaseModel):
    # Joined active/planned readings: the screen opens on these.
    current: list[CurrentNoteContext]
    # The caller's own shelf, for adding and reading private thoughts.
    shelf: list[ShelfNoteContext]
    # Finished readings she joined, newest first.
    history: list[CurrentNoteContext]
