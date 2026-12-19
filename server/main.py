import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from server.bot import bot as bot_module
from server.bot.webhook import router as webhook_router
from server.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    # Mounted here rather than at import so importing this module never reads settings.
    # It still comes after every router, which is all the catch-all needs.
    mount_front_end(app, settings.static_dir)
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


class ImmutableStaticFiles(StaticFiles):
    """Vite fingerprints everything under /assets, so a given URL never changes content."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


# Paths owned by the server: an unknown one under these is a real 404, never the SPA shell.
SERVER_PREFIXES = ("api/", "tg/")


def mount_front_end(app: FastAPI, static_dir: Path) -> None:
    """Serve the built mini app from the same origin as the API, so there is no CORS.

    Must run after every router is included: the catch-all matches any GET path.
    """
    index = static_dir / "index.html"
    if not index.is_file():
        # Development: Vite serves the app, and the dev image does not build it.
        return

    app.mount("/assets", ImmutableStaticFiles(directory=static_dir / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path.startswith(SERVER_PREFIXES):
            raise HTTPException(status_code=404)
        # Client-side routes must survive a reload, and a stale shell would point at
        # asset hashes that no longer exist after a deploy.
        return FileResponse(index, headers={"Cache-Control": "no-store"})


def create_app() -> FastAPI:
    app = FastAPI(title="bookclub", lifespan=lifespan)
    app.include_router(webhook_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
