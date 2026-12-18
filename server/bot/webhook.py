import hmac

from aiogram import Bot
from fastapi import APIRouter, Depends, HTTPException, Request
from aiogram.types import Update

from server.bot.bot import dispatcher, get_bot
from server.config import get_settings

router = APIRouter()

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


@router.post("/tg/webhook")
async def telegram_webhook(request: Request, bot: Bot = Depends(get_bot)) -> dict:
    supplied = request.headers.get(SECRET_HEADER, "")
    # Constant-time comparison: the header is a shared secret.
    if not hmac.compare_digest(supplied.encode(), get_settings().webhook_secret.encode()):
        raise HTTPException(status_code=403)
    update = Update.model_validate(await request.json(), context={"bot": bot})
    await dispatcher.feed_update(bot, update)
    return {"ok": True}
