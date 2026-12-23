from pydantic import BaseModel, ConfigDict


class BookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    author: str | None
    pages: int | None
    # The cover itself is at GET /api/books/{id}/cover; this says whether there is one to ask for.
    has_cover: bool
