"""Telling the group about a new reading.

Written for stage 4's `POST /api/admin/readings/{id}/announce` and deliberately not called yet:
creating a reading does not announce it. (Stage 4 makes the announcement a photo; this text
version is the part that carries over: link, locale, plain-text handling.)

The message is plain text. A book title is whatever an admin typed, and Telegram's parse modes
(HTML, MarkdownV2) turn `<`, `*`, `_`, `[` and friends into markup or into a 400 for text it
cannot parse. So `parse_mode=None` is passed explicitly (aiogram's "use the default" is a
sentinel, an explicit None means "none"), and the title is never escaped or reformatted:
it reaches the chat character for character and no markup in it is interpreted. Residual:
Telegram still auto-links URLs and `@mentions` it finds in plain text.

The link button is a plain `url` button to the mini app's direct link. `web_app` buttons work
only in a private chat; in a group Telegram does not render them.

The language is the club's, never the admin's: a group message is read by everyone.
"""

import logging
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from server.bot import bot as bot_module
from server.config import get_settings
from server.db.models import Book, Club, Reading
from server.i18n import resolve_locale, t

logger = logging.getLogger(__name__)


def _discussion_time(reading: Reading, club: Club) -> str:
    try:
        zone = ZoneInfo(club.timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        zone = ZoneInfo("UTC")
    return reading.discussion_at.astimezone(zone).strftime("%Y-%m-%d %H:%M")


def announcement_text(locale: str, club: Club, book: Book, reading: Reading) -> str:
    lines = [t(locale, "reading-announcement-title", title=book.title)]
    if book.author:
        lines.append(t(locale, "reading-announcement-author", author=book.author))
    if reading.group_label:
        lines.append(t(locale, "reading-announcement-group", group=reading.group_label))
    lines.append(
        t(
            locale,
            "reading-announcement-window",
            start=reading.starts_on.isoformat(),
            end=reading.ends_on.isoformat(),
        )
    )
    if reading.discussion_at is not None:
        lines.append(
            t(locale, "reading-announcement-discussion", when=_discussion_time(reading, club))
        )
    return "\n".join(lines)


class NotLinkedError(RuntimeError):
    """The club has no linked group: there is nowhere to announce."""


async def announce_reading(club: Club, book: Book, reading: Reading) -> int:
    """Post the announcement to the club's group and return the message's id.

    A club with no linked group cannot announce: `NotLinkedError` instead (the admin links a
    group in the app first). Telegram errors propagate: the caller decides which of them are
    final (a refusal) and which may pass (an outage). `reading.id` must already be assigned.
    """
    if club.tg_chat_id is None:
        raise NotLinkedError(f"club {club.id} is not linked to a group")
    bot = bot_module.get_bot()
    username = (await bot.me()).username
    settings = get_settings()
    link = f"https://t.me/{username}/{settings.mini_app_name}?startapp=reading_{reading.id}"
    locale = resolve_locale(club_locale=club.locale)
    message = await bot.send_message(
        club.tg_chat_id,
        announcement_text(locale, club, book, reading),
        parse_mode=None,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=t(locale, "reading-announcement-open"), url=link)]
            ]
        ),
    )
    return message.message_id
