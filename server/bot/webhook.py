import hmac
import logging

from aiogram.types import Update
from fastapi import APIRouter, HTTPException, Request

from server.bot import bot as bot_module
from server.config import get_settings

logger = logging.getLogger(__name__)

router = APIRouter()

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


@router.post("/tg/webhook")
async def telegram_webhook(request: Request) -> dict:
    supplied = request.headers.get(SECRET_HEADER, "")
    # Constant-time comparison: the header is a shared secret. Bytes, so a non-ASCII
    # header is a plain mismatch rather than a TypeError.
    if not hmac.compare_digest(supplied.encode(), get_settings().webhook_secret.encode()):
        raise HTTPException(status_code=403)

    # Built only after the secret check, so an unauthenticated request constructs nothing.
    bot = bot_module.get_bot()
    try:
        update = Update.model_validate(await request.json(), context={"bot": bot})
        await bot_module.dispatcher.feed_update(bot, update)
    except Exception:
        # Telegram redelivers on a 5xx, so one poison update would be retried forever.
        # Log it loudly and acknowledge it.
        logger.exception("Failed to process a Telegram update; acknowledging it anyway")
    return {"ok": True}
