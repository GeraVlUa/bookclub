from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from server.bot.setup import router as setup_router
from server.config import get_settings
from server.i18n import resolve_locale, t

router = Router(name="private")
router.include_router(setup_router)


def _open_app_keyboard(locale: str) -> InlineKeyboardMarkup:
    # web_app buttons are valid only in a private chat; a group message must use a
    # plain url button instead, so this keyboard is deliberately not shared.
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t(locale, "start-open-app"),
                    web_app=WebAppInfo(url=get_settings().public_url),
                )
            ]
        ]
    )


@router.message(CommandStart(), F.chat.type == "private")
async def start(message: Message) -> None:
    # No member or club is known yet at this point, hence the default locale.
    locale = resolve_locale(None, None)
    await message.answer(t(locale, "start-greeting"), reply_markup=_open_app_keyboard(locale))


@router.message(Command("help"), F.chat.type == "private")
async def help_command(message: Message) -> None:
    locale = resolve_locale(None, None)
    await message.answer(t(locale, "help-message"), reply_markup=_open_app_keyboard(locale))
