"""The HTTP API, grouped by domain under one `/api` prefix.

Handlers live in the module of the resource they touch; admin endpoints keep their `/api/admin`
URL prefix but live in the same domain module as the member-facing ones.
"""

from fastapi import APIRouter

from server.api import auth, books, clubs, home, notes, readings, session, shelf, timezones, users

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router)
api_router.include_router(session.router)
api_router.include_router(timezones.router)
api_router.include_router(clubs.router)
api_router.include_router(users.router)
api_router.include_router(notes.router)
api_router.include_router(books.router)
api_router.include_router(shelf.router)
api_router.include_router(readings.router)
api_router.include_router(home.router)
