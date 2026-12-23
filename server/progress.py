"""Progress is stored as a percentage and shown as pages (design doc 7.4): the same position in an
audiobook, an e-book and a paperback is the same percentage but not the same page."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from server.db.models import Book


def to_page(pct: Decimal, book: Book) -> int | None:
    """The page `pct` percent into the book, rounded half up; None when the book has no page
    count (an audiobook, or a book entered without one), so the client shows the percentage.

    A book has no page 0: any position past the start is page 1 at the least, and exactly 0 is
    page 0, meaning "not started"."""
    if not book.pages:
        return None
    page = int((pct * book.pages / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return max(page, 1) if pct > 0 else 0


# The longest book the app accepts. `to_pct` and `to_page` round-trip only below 10 000 pages (a
# hundredth of a percent is then under half a page), so books are bounded where they are created.
MAX_BOOK_PAGES = 9999

_HUNDREDTH = Decimal("0.01")


class UnknownBookLength(Exception):
    """The unit needs a length the book does not have: pages without a page count, or minutes
    (a book carries no audio duration). The endpoint turns it into a 400."""


def to_pct(value: Decimal, unit: Literal["page", "percent", "minutes"], book: Book) -> Decimal:
    """The position `value` stands for, as a percentage 0..100 with two decimals, rounded half up.

    The inverse of `to_page`, and the pair does not drift: for any book up to `MAX_BOOK_PAGES`
    pages (the bound enforced when a book is created; a larger count would break this),
    `to_page(to_pct(p, "page", book), book) == p` for every page `p` in the book (a hundredth of
    a percent is then under half a page). Everything is `Decimal`: the client reproduces the
    number from the parts, and binary floating point would round `1/32` to the even neighbour
    instead of up.

    A page past the end of the book (an e-book's pages are not the paperback's) is the end of the
    book; the caller keeps what she typed in `raw_value`. Any value above 0 is at least 0.01, so a
    first page of an enormous book is never read back as "not started".

    Raises `UnknownBookLength` for a page when the book has no page count, and for minutes always
    (the API does not offer minutes; this is the guard for the day it might):
    no book records how long its audio is, and treating minutes as pages would publish a made-up
    position to the whole group.
    """
    if unit == "percent":
        raw = value
    elif unit == "page":
        if not book.pages:
            raise UnknownBookLength("this book has no page count: enter a percentage instead")
        raw = value * 100 / book.pages
    else:
        raise UnknownBookLength("this book has no duration to measure minutes against: enter a page or a percentage instead")
    pct = min(max(raw, Decimal(0)), Decimal(100)).quantize(_HUNDREDTH, rounding=ROUND_HALF_UP)
    return max(pct, _HUNDREDTH) if value > 0 else pct
