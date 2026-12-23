from datetime import date
from typing import Literal

from pydantic import BaseModel

from server.schemas.book import BookOut

ShelfStatus = Literal["read", "reading", "own"]


class ShelfItem(BaseModel):
    """One book on the caller's own shelf."""

    book: BookOut
    status: ShelfStatus
    # Optional 1..5 kisses; null until she rates it.
    rating: int | None
    # The day she finished it, for `read`; null otherwise. Drives the year statistics.
    finished_on: date | None
    # Whether she may edit the book's details (title, author, pages, cover): only a book she
    # added herself and that no club reading uses.
    can_edit: bool


class ShelfCounts(BaseModel):
    read: int
    reading: int
    own: int


class ShelfPage(BaseModel):
    items: list[ShelfItem]
    total: int
    page: int
    page_size: int
    # Totals per status under the current search and year (read is limited to the year window).
    counts: ShelfCounts
    # Years in which she finished at least one book, newest first. The current year is always
    # available to the app even when it has no finished books yet.
    years: list[int]


class ShelfStatsOut(BaseModel):
    books_read: int
    pages_read: int
    discussions: int
    # Books finished per month, January..December (12 numbers).
    monthly: list[int]
    # 1..12 of the month with the most finished books; null when none were finished.
    best_month: int | None
    best_month_count: int
