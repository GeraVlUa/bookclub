import hmac
import logging

from aiogram.types import Update
from fastapi import APIRouter, HTTPException, Request

from server.bot import bot as bot_module
from server.config import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["webhook"])

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"

@router.post("/tg/webhook")
async def telegram_webhook(request: Request) -> dict:
    supplied = request.headers.get(SECRET_HEADER, "")
    # Constant-time comparison: the header is a shared secret. Bytes, so a non-ASCII
    # header is a plain mismatch rather than a TypeError.
    if not hmac.compare_digest(supplied.encode(), get_settings().webhook_secret.get_secret_value().encode()):
        raise HTTPException(status_code=403)

    # Built only after the secret check, so an unauthenticated request constructs nothing.
    bot = bot_module.get_bot()
    try:
        update = Update.model_validate(await request.json(), context={"bot": bot})
    except Exception:
        # An update we cannot even parse will never parse: redelivery would only repeat the
        # failure forever. Log it loudly and acknowledge it.
        logger.exception("Could not parse a Telegram update; acknowledging it anyway")
        return {"ok": True}
    try:
        await bot_module.dispatcher.feed_update(bot, update)
    except Exception:
        # A handler failed. Handlers now write to the database (the club is created when the bot
        # joins a group), so acknowledging would lose the update for good over a transient
        # error. A 5xx makes Telegram redeliver it, so every handler must be safe to run twice.
        # The cost: a handler that fails deterministically is retried until Telegram gives up
        # (it does, after a bounded number of attempts) and the log line below repeats.
        logger.exception("A handler failed on a Telegram update; answering 500 so it is redelivered")
        raise HTTPException(status_code=500, detail="update processing failed") from None
    return {"ok": True}
