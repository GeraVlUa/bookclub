from datetime import datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict


class ParticipationOut(BaseModel):
    """A member's place in one reading. Her positions are the progress log, not this row."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    reading_id: int
    member_id: int
    joined_at: AwareDatetime
