from pydantic import BaseModel


class ErrorOut(BaseModel):
    """The body of a refusal raised by our own code: `{"detail": "<developer-facing text>"}`.

    Not the 422 of request validation, whose `detail` is a list (FastAPI declares that one)."""

    detail: str
