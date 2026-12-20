import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from server.api.admin.books import router as books_router
from server.api.admin.readings import router as readings_router
from server.api.covers import router as covers_router
from server.api.home import router as home_router
from server.api.readings import router as join_router
from server.api.session import router as session_router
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
                    f"{settings.public_url}/tg/webhook",
                    secret_token=settings.webhook_secret.get_secret_value(),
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


# Paths owned by the server: an unknown one under these is a real 404, never the SPA shell.
SERVER_PREFIXES = ("api/", "tg/")
# FastAPI's interactive documentation and the schema behind it: a complete map of the API, so
# they exist only in development.
DOC_PATHS = ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json")

# What the mini app loads, and nothing else. Each source is there for a stated reason:
#   script-src   telegram.org serves telegram-web-app.js; the Vite bundle is same-origin.
#   style-src    Google Fonts' stylesheet; 'unsafe-inline' because React sets style="" attributes
#                (inline styles cannot run code, unlike inline scripts, which stay forbidden).
#   font-src     the font files Google's stylesheet points at.
#   img-src      covers are fetched with the session token and shown from blob: URLs; avatars
#                come from Telegram's CDN, whose host names are not documented, hence https:.
#   connect-src  the API is the same origin.
# There is deliberately no frame-ancestors and no X-Frame-Options: Telegram's web clients frame
# the app, its documentation does not list their origins, and a guess would stop the app opening.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' https://telegram.org",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data: blob: https:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ]
)
ALL_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


def register_front_end(app: FastAPI) -> None:
    """Serve the built mini app from the same origin as the API, so there is no CORS.

    Both routes resolve the build directory per request, so building the app never reads
    settings and a missing build (development) simply answers 404. Must be called after
    every router is included: the catch-all matches any path.
    """

    @app.api_route("/assets/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def asset(path: str) -> FileResponse:
        assets = (get_settings().static_dir / "assets").resolve()
        file = (assets / path).resolve()
        if not file.is_relative_to(assets) or not file.is_file():
            raise HTTPException(status_code=404)
        # Vite fingerprints everything under /assets, so a URL never changes content.
        return FileResponse(file, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.api_route("/{path:path}", methods=ALL_METHODS, include_in_schema=False)
    async def spa(path: str, request: Request) -> FileResponse:
        index = get_settings().static_dir / "index.html"
        if (
            request.method not in ("GET", "HEAD")
            or path.startswith(SERVER_PREFIXES)
            or not index.is_file()
        ):
            raise HTTPException(status_code=404)
        # Client-side routes must survive a reload, and a stale shell would point at
        # asset hashes that no longer exist after a deploy.
        return FileResponse(index, headers={"Cache-Control": "no-store"})


def create_app() -> FastAPI:
    app = FastAPI(title="bookclub", lifespan=lifespan)

    @app.middleware("http")
    async def hide_documentation_outside_development(request: Request, call_next):
        # Decided per request, not when the app is built: building must not read settings (the
        # type generator imports the app with placeholders, and `app.openapi()` keeps working
        # because only the routes are hidden, not the schema). Runs before routing, so the SPA
        # catch-all cannot answer these paths with the shell either.
        if request.url.path.rstrip("/") in DOC_PATHS and get_settings().env != "development":
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        return await call_next(request)


    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        # The app's URLs can carry ids and start parameters; they are not for other sites.
        response.headers["Referrer-Policy"] = "no-referrer"
        # No CSP in development: Swagger UI runs inline code from a CDN, and the mini app is
        # served by Vite there, not by this process.
        if get_settings().env != "development":
            response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        return response

    app.include_router(webhook_router)
    app.include_router(session_router)
    app.include_router(books_router)
    app.include_router(readings_router)
    app.include_router(covers_router)
    app.include_router(home_router)
    app.include_router(join_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    register_front_end(app)
    return app


app = create_app()
