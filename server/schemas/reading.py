from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    NaiveDatetime,
    StringConstraints,
    field_validator,
    model_validator,
)

# Stripped before the length check; a label of only spaces means "no label".
GroupLabel = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


def _blank_label_is_none(value: str | None) -> str | None:
    return value or None


def _one_discussion_field(model: BaseModel) -> None:
    # Sent together they could disagree, and neither is obviously the one meant.
    if {"discussion_at", "discussion_at_local"} <= model.model_fields_set:
        raise ValueError("give discussion_at or discussion_at_local, not both")


class ReadingIn(BaseModel):
    """`status` can be `finished` so the club's history can be imported with past dates; a
    reading is never created `active` (that is derived from the dates later) or `cancelled`."""

    model_config = ConfigDict(extra="forbid")

    book_id: int
    group_label: GroupLabel | None = None
    starts_on: date
    ends_on: date
    # An instant, so a naive wall-clock time is refused rather than guessed at.
    discussion_at: AwareDatetime | None = None
    # The same thing as a wall-clock time in the club's own zone, which the server turns into
    # an instant. For clients that know what time was typed but not which zone the club is in.
    discussion_at_local: NaiveDatetime | None = None
    status: Literal["planned", "finished"] = "planned"

    _label = field_validator("group_label")(_blank_label_is_none)

    @model_validator(mode="after")
    def window_does_not_end_before_it_starts(self) -> Self:
        if self.ends_on < self.starts_on:
            raise ValueError("ends_on must not be before starts_on")
        return self

    @model_validator(mode="after")
    def discussion_is_given_one_way(self) -> Self:
        _one_discussion_field(self)
        return self


class ReadingPatch(BaseModel):
    """Only what the admin sends changes. The book, the club and the status are not here: a
    wrong book is a new reading, and cancelling has its own verb."""

    model_config = ConfigDict(extra="forbid")

    group_label: GroupLabel | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    discussion_at: AwareDatetime | None = None
    # Null clears the discussion here too, exactly as it does for `discussion_at`.
    discussion_at_local: NaiveDatetime | None = None

    _label = field_validator("group_label")(_blank_label_is_none)

    @model_validator(mode="after")
    def discussion_is_given_one_way(self) -> Self:
        _one_discussion_field(self)
        return self

    @model_validator(mode="after")
    def the_window_is_never_removed(self) -> Self:
        # Null means "clear it" for the label and the discussion, but a reading always has a
        # window: sending null for a date is a mistake, not an instruction.
        for name in ("starts_on", "ends_on"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be cleared")
        return self


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    book_id: int
    group_label: str | None
    starts_on: date | None
    ends_on: date | None
    discussion_at: AwareDatetime | None
    status: Literal["planned", "active", "finished", "cancelled"]
    # Whether the group has been told, from `announce_message_id`. Always false until stage 4's
    # announce endpoint exists and fills that column.
    announced: bool
