"""Progress is stored as a percentage and shown as pages (design doc 7.4): the same position in an
audiobook, an e-book and a paperback is the same percentage but not the same page."""

from decimal import ROUND_HALF_UP, Decimal

from server.db.models import Book


def to_page(pct: Decimal, book: Book) -> int | None:
    """The page `pct` percent into the book, rounded half up; None when the book has no page
    count (an audiobook, or a book entered without one), so the client shows the percentage."""
    if not book.pages:
        return None
    return int((pct * book.pages / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
