from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class ParticipationOut(BaseModel):
    """A member's place in one reading. Her positions are the progress log, not this row."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    reading_id: int
    member_id: int
    joined_at: AwareDatetime
    # Null until she finishes the book; the rating stays null if she closed it without one.
    finished_at: AwareDatetime | None
    rating: int | None


class FinishIn(BaseModel):
    """Closing a book. The rating is optional on purpose: if a rating were required, some people
    would simply never tap "finished"."""

    # Strict: a JSON `true`, `"5"` or `2.5` is not a rating.
    rating: Annotated[int, Field(strict=True, ge=1, le=5)] | None = None
