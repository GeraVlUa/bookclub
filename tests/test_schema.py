from sqlalchemy import UniqueConstraint

from server.db.models import Base

CLUB_SCOPED = ["clubs", "members", "books", "readings", "participations",
               "progress", "notes", "attendance", "wishes"]


def test_every_table_is_club_scoped():
    # clubs itself is scoped by its own id
    for name in CLUB_SCOPED:
        table = Base.metadata.tables[name]
        assert "club_id" in table.c or name == "clubs", name


def test_progress_is_numeric_5_2():
    col = Base.metadata.tables["progress"].c.pct
    assert (col.type.precision, col.type.scale) == (5, 2)


def test_member_unique_per_club():
    uniques = {tuple(sorted(c.columns.keys()))
               for c in Base.metadata.tables["members"].constraints
               if isinstance(c, UniqueConstraint)}
    assert ("club_id", "tg_user_id") in uniques


def test_participation_unique_per_reading_and_member():
    uniques = {tuple(sorted(c.columns.keys()))
               for c in Base.metadata.tables["participations"].constraints
               if isinstance(c, UniqueConstraint)}
    assert ("member_id", "reading_id") in uniques


def test_raw_unit_accepts_only_the_three_units():
    assert set(Base.metadata.tables["progress"].c.raw_unit.type.enums) == {
        "page", "percent", "minutes"}


async def test_migration_creates_every_table(migrated_db):
    names = await migrated_db.table_names()
    assert set(CLUB_SCOPED) <= set(names)


async def test_migrated_schema_enforces_constraints(migrated_db):
    # The database itself, not the Python model, must reject a duplicate join
    # and an out-of-range position.
    import sqlalchemy as sa
    from sqlalchemy.exc import IntegrityError

    async with migrated_db.engine.begin() as conn:
        await conn.execute(sa.text("INSERT INTO clubs (id, tg_chat_id, title) VALUES (1, 1, 'c')"))
        await conn.execute(sa.text(
            "INSERT INTO members (id, club_id, tg_user_id, first_name) VALUES (1, 1, 10, 'a')"))
        await conn.execute(sa.text("INSERT INTO books (id, club_id, title) VALUES (1, 1, 'b')"))
        await conn.execute(sa.text(
            "INSERT INTO readings (id, club_id, book_id) VALUES (1, 1, 1)"))
        await conn.execute(sa.text(
            "INSERT INTO participations (id, club_id, reading_id, member_id) VALUES (1, 1, 1, 1)"))

    async def fails(sql):
        try:
            async with migrated_db.engine.begin() as conn:
                await conn.execute(sa.text(sql))
        except IntegrityError:
            return True
        return False

    assert await fails(
        "INSERT INTO participations (club_id, reading_id, member_id) VALUES (1, 1, 1)")
    assert await fails(
        "INSERT INTO progress (club_id, participation_id, pct, raw_value, raw_unit) "
        "VALUES (1, 1, 100.01, 1, 'page')")


async def test_migration_matches_models(migrated_db):
    # A model edited without a new migration shows up here as a non-empty diff.
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    def diff(conn):
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        return compare_metadata(ctx, Base.metadata)

    async with migrated_db.engine.connect() as conn:
        assert await conn.run_sync(diff) == []


def test_importing_session_needs_no_settings(monkeypatch):
    import importlib
    import sys

    from server.config import get_settings

    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_settings.cache_clear()
    import server.db

    # monkeypatch restores the original module object (and the package attribute) afterwards,
    # so no later test sees a different `server.db.session` than its consumers hold.
    monkeypatch.delitem(sys.modules, "server.db.session", raising=False)
    if hasattr(server.db, "session"):
        monkeypatch.setattr(server.db, "session", server.db.session)
    importlib.import_module("server.db.session")
    get_settings.cache_clear()
