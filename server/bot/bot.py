"""The bot object and dispatcher.

Importing this module reads no settings and opens no connection: the Bot is built on
first use by get_bot(), the way the database engine is.
"""

import logging
from functools import lru_cache

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramUnauthorizedError

from server.bot.handlers import router
from server.config import get_settings

logger = logging.getLogger(__name__)

dispatcher = Dispatcher()
dispatcher.include_router(router)


@lru_cache
def get_bot() -> Bot:
    return Bot(get_settings().bot_token.get_secret_value())


async def run_polling(bot: Bot, dp: Dispatcher) -> None:
    """Long polling for local development, safe to run as a background task.

    A placeholder or revoked BOT_TOKEN must not take the app down or spin in a retry
    loop: check the token once, log one line, and return. The API keeps serving.
    """
    try:
        await bot.get_me()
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
