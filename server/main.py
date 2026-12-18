import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from server.bot import bot as bot_module
from server.bot.webhook import router as webhook_router
from server.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    polling: asyncio.Task | None = None
    bot = None
    if settings.run_bot:
        bot = bot_module.get_bot()
    try:
        if bot is not None:
            if settings.env == "production":
                await bot.set_webhook(
                    f"{settings.public_url}/tg/webhook", secret_token=settings.webhook_secret
                )
            else:
                # Development: long polling, so the bot needs no public URL.
                polling = asyncio.create_task(bot_module.run_polling(bot, bot_module.dispatcher))
        yield
    finally:
        if polling is not None:
            polling.cancel()
            await asyncio.gather(polling, return_exceptions=True)
        if bot is not None:
            await bot.session.close()


app = FastAPI(title="bookclub", lifespan=lifespan)
app.include_router(webhook_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
