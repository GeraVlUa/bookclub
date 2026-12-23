"""The bot object and dispatcher.

Importing this module reads no settings and opens no connection: the Bot is built on
first use by get_bot(), the way the database engine is.
"""

import logging
from functools import lru_cache

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    MenuButtonWebApp,
    WebAppInfo,
)

from server.bot.handlers import router
from server.config import get_settings
from server.i18n import resolve_locale, t

logger = logging.getLogger(__name__)

dispatcher = Dispatcher()
dispatcher.include_router(router)

# Telegram's command descriptions can be localized per language_code. English is the default
# (no language_code), Ukrainian overrides it for Ukrainian clients.
COMMAND_LOCALES = ("en", "ua")


@lru_cache
def get_bot() -> Bot:
    return Bot(get_settings().bot_token.get_secret_value())


async def configure_bot_ui(bot: Bot) -> None:
    """Set private-chat commands and the persistent 'Open app' menu button.

    Both are best effort: a Telegram problem while decorating the bot must not stop the API
    or polling. Commands are private-chat only, so groups keep a clean menu. The menu button
    has one label per bot (Telegram has no per-club label), so it uses the default locale; the
    URL is the same generic app entry either way.
    """
    settings = get_settings()
    try:
        # Clear commands inherited from BotFather/default, then offer only /start and /help
        # in private chats; there is nothing for the bot to answer with a command in a group.
        await bot.delete_my_commands()
        await bot.delete_my_commands(scope=BotCommandScopeAllGroupChats())
        for language_code in COMMAND_LOCALES:
            locale = resolve_locale(telegram_language_code=language_code)
            commands = [
                BotCommand(command=name, description=t(locale, f"bot-command-{name}"))
                for name in ("start", "help")
            ]
            await bot.set_my_commands(
                commands,
                scope=BotCommandScopeAllPrivateChats(),
                language_code=None if language_code == "en" else language_code,
            )
    except Exception:
        logger.warning(
            "Could not register bot commands; the bot still runs with its existing menu",
            exc_info=True,
        )

    try:
        locale = resolve_locale()
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text=t(locale, "start-open-app"),
                web_app=WebAppInfo(url=settings.public_url),
            )
        )
    except Exception:
        logger.warning(
            "Could not set the bot menu button; /start and /help still open the app",
            exc_info=True,
        )


async def run_polling(bot: Bot, dp: Dispatcher) -> None:
    """Long polling for local development, safe to run as a background task.

    A placeholder or revoked BOT_TOKEN must not take the app down or spin in a retry
    loop: check the token once, log one line, and return. The API keeps serving.
    """
    try:
        await bot.get_me()
        # Only after Telegram accepts the token: an invalid token should produce exactly one
        # error line, not extra calls for commands and the menu button.
        await configure_bot_ui(bot)
        # handle_signals=False: uvicorn owns SIGINT/SIGTERM, not aiogram.
        await dp.start_polling(bot, handle_signals=False)
    except TelegramUnauthorizedError:
        logger.error(
            "BOT_TOKEN is missing or invalid (Telegram rejected it): the bot is not running. "
            "The API is still serving. Set a real token from @BotFather in .env and restart."
        )
    except Exception:
        logger.exception(
            "Polling stopped with an unexpected error: the bot is not running. "
            "A network failure at boot lands here too, so check the connection before the token."
        )
