from sqlalchemy import UniqueConstraint

from server.db.models import Base

# Tables whose rows belong to one club. `clubs` is scoped by its own id; `users` is global
# (one row per Telegram account across clubs) and `chat_installations` is the bot's own
# presence registry, also global.
CLUB_SCOPED = ["club_members", "books", "readings", "participations",
               "progress", "notes", "attendance", "user_books"]


def test_every_table_is_club_scoped():
    # clubs itself is scoped by its own id
    for name in CLUB_SCOPED:
        table = Base.metadata.tables[name]
        assert "club_id" in table.c or name == "clubs", name


def test_users_are_global_not_club_scoped():
    table = Base.metadata.tables["users"]
    assert "club_id" not in table.c
    # Identity lives in external_providers, not on the global user.
    assert "tg_user_id" not in table.c
    assert "is_club_creator" not in table.c
    assert "language_code" not in table.c
    assert {"first_name", "last_name"} <= set(table.c.keys())


def test_external_providers_are_unique_and_bounded():
    table = Base.metadata.tables["external_providers"]
    uniques = {tuple(sorted(c.columns.keys()))
               for c in table.constraints
               if isinstance(c, UniqueConstraint)}
    assert ("ext_id", "provider") in uniques
    assert ("provider", "user_id") in uniques
    assert {"provider", "ext_id", "password_hash", "verified_at"} <= set(table.c.keys())


def test_club_members_membership_key_role_and_settings():
    table = Base.metadata.tables["club_members"]
    assert tuple(c.name for c in table.primary_key.columns) == ("club_id", "user_id")
    assert "role" in table.c
    assert "settings" in table.c
    # The app language moved to the user's own settings; the club keeps its locale for
    # announcements and as a fallback.
    assert "locale" not in table.c
    assert "dm_allowed" not in table.c


def test_club_has_one_owner():
    clubs = Base.metadata.tables["clubs"]
    assert clubs.c.owner_id.nullable is False


def test_timezones_are_a_small_dictionary():
    table = Base.metadata.tables["timezones"]
    assert tuple(c.name for c in table.primary_key.columns) == ("name",)


def test_user_settings_are_a_global_key_value_table():
    table = Base.metadata.tables["user_settings"]
    assert "club_id" not in table.c
    assert {"id", "user_id", "key", "value"} <= set(table.c.keys())
    uniques = {tuple(sorted(c.columns.keys()))
               for c in table.constraints
               if isinstance(c, UniqueConstraint)}
    assert ("key", "user_id") in uniques


def test_participation_unique_per_reading_and_user():
    uniques = {tuple(sorted(c.columns.keys()))
               for c in Base.metadata.tables["participations"].constraints
               if isinstance(c, UniqueConstraint)}
    assert ("reading_id", "user_id") in uniques


def test_club_chat_and_invite_are_unique_and_the_chat_optional():
    clubs = Base.metadata.tables["clubs"]
    # A club exists without a group until an admin links one...
    assert clubs.c.tg_chat_id.nullable
    # ...one chat maps to at most one club, and one invite code to at most one club.
    assert clubs.c.tg_chat_id.unique
    assert clubs.c.invite_code.unique


def test_installations_carry_no_club():
    # The link lives on clubs.tg_chat_id now; the registry is pure presence.
    table = Base.metadata.tables["chat_installations"]
    assert "club_id" not in table.c
    assert table.c.tg_chat_id.unique


def test_progress_is_numeric_5_2():
    col = Base.metadata.tables["progress"].c.pct
    assert (col.type.precision, col.type.scale) == (5, 2)


def test_raw_unit_accepts_only_the_three_units():
    assert set(Base.metadata.tables["progress"].c.raw_unit.type.enums) == {
        "page", "percent", "minutes"}


async def test_migration_creates_every_table(migrated_db):
    names = await migrated_db.table_names()
    assert set(CLUB_SCOPED) <= set(names)
    assert {"clubs", "users", "club_members", "chat_installations"} <= set(names)
    assert {"external_providers", "auth_sessions", "auth_tokens"} <= set(names)
    assert {"timezones", "user_settings"} <= set(names)


async def test_migrated_schema_enforces_constraints(migrated_db):
    # The database itself, not the Python model, must reject a duplicate join, a duplicate
    # chat link and an out-of-range position.
    import sqlalchemy as sa
    from sqlalchemy.exc import IntegrityError

    async with migrated_db.engine.begin() as conn:
        await conn.execute(sa.text(
            "INSERT INTO users (id, first_name) VALUES (1, 'a')"))
        await conn.execute(sa.text(
            "INSERT INTO external_providers (user_id, provider, ext_id) "
            "VALUES (1, 'telegram', '10')"))
        await conn.execute(sa.text(
            "INSERT INTO clubs (id, tg_chat_id, title, invite_code, owner_id) "
            "VALUES (1, 100, 'c', 'code-1', 1)"))
        await conn.execute(sa.text(
            "INSERT INTO club_members (club_id, user_id, role) VALUES (1, 1, 'owner')"))
        await conn.execute(sa.text(
            "INSERT INTO books (id, club_id, title) VALUES (1, 1, 'b')"))
        await conn.execute(sa.text(
            "INSERT INTO readings (id, club_id, book_id) VALUES (1, 1, 1)"))
        await conn.execute(sa.text(
            "INSERT INTO participations (id, club_id, reading_id, user_id) VALUES (1, 1, 1, 1)"))
        await conn.execute(sa.text(
            "INSERT INTO user_settings (user_id, key, value) VALUES (1, 'locale', to_jsonb('ua'::text))"))

    async def fails(sql):
        try:
            async with migrated_db.engine.begin() as conn:
                await conn.execute(sa.text(sql))
        except IntegrityError:
            return True
        return False

    assert await fails(
        "INSERT INTO participations (club_id, reading_id, user_id) VALUES (1, 1, 1)")
    # One chat, one club: a second club claiming the same chat is refused.
    assert await fails(
        "INSERT INTO clubs (id, tg_chat_id, title, owner_id) VALUES (2, 100, 'd', 1)")
    # One invite code, one club.
    assert await fails(
        "INSERT INTO clubs (id, title, invite_code, owner_id) VALUES (3, 'e', 'code-1', 1)")
    # A club may exist with no chat at all (null is not a duplicate).
    assert not await fails(
        "INSERT INTO clubs (id, title, owner_id) VALUES (4, 'f', 1)")
    assert await fails(
        "INSERT INTO progress (club_id, participation_id, pct, raw_value, raw_unit) "
        "VALUES (1, 1, 100.01, 1, 'page')")
    # One value per user and key.
    assert await fails(
        "INSERT INTO user_settings (user_id, key, value) VALUES (1, 'locale', to_jsonb('en'::text))")


async def test_migration_seeds_the_supported_timezones(migrated_db):
    import sqlalchemy as sa

    async with migrated_db.engine.connect() as conn:
        names = (await conn.execute(sa.text("SELECT name FROM timezones"))).scalars().all()
    assert set(names) == {"UTC", "Europe/Kyiv", "Europe/Berlin"}


async def test_migration_matches_models(migrated_db):
    # A model edited without a new migration shows up here as a non-empty diff.
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    def diff(conn):
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        return compare_metadata(ctx, Base.metadata)

    async with migrated_db.engine.connect() as conn:
        assert await conn.run_sync(diff) == []


async def test_0007_backfills_user_books_from_participations():
    import os
    import subprocess
    import sys

    import sqlalchemy as sa
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine

    from tests.conftest import REQUIRED_ENV, ROOT

    dev_url = make_url(os.environ["DATABASE_URL"])
    name = "bookclub_backfill_test"
    admin = create_async_engine(dev_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
    test_url = dev_url.set(database=name)
    env = {
        **os.environ,
        "JWT_SECRET": REQUIRED_ENV["JWT_SECRET"],
        "WEBHOOK_SECRET": REQUIRED_ENV["WEBHOOK_SECRET"],
        "DATABASE_URL": test_url.render_as_string(hide_password=False),
    }
    engine = create_async_engine(test_url)
    try:
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "0006"],
            cwd=ROOT, env=env, check=True, capture_output=True,
        )
        async with engine.begin() as conn:
            await conn.execute(sa.text(
                "INSERT INTO clubs (id, title, timezone) VALUES (1, 'Клуб', 'Europe/Kyiv')"))
            await conn.execute(sa.text(
                "INSERT INTO users (id, tg_user_id, first_name) VALUES (1, 10, 'a')"))
            await conn.execute(sa.text(
                "INSERT INTO club_users (club_id, user_id, role) VALUES (1, 1, 'admin')"))
            await conn.execute(sa.text(
                "INSERT INTO books (id, club_id, title) VALUES (1, 1, 'b1'), (2, 1, 'b2')"))
            await conn.execute(sa.text(
                "INSERT INTO readings (id, club_id, book_id, status) VALUES "
                "(1, 1, 1, 'active'), (2, 1, 1, 'finished'), (3, 1, 1, 'cancelled'), "
                "(4, 1, 2, 'active')"))
            await conn.execute(sa.text(
                "INSERT INTO participations (club_id, reading_id, user_id, finished_at, rating) "
                "VALUES (1, 1, 1, NULL, NULL), "
                "(1, 2, 1, '2025-03-01 22:30:00+00', 4), "
                "(1, 3, 1, NULL, NULL), "
                "(1, 4, 1, NULL, NULL)"))
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT, env=env, check=True, capture_output=True,
        )
        async with engine.connect() as conn:
            rows = (await conn.execute(sa.text(
                "SELECT book_id, status, rating, finished_on::text FROM user_books "
                "ORDER BY book_id"))).all()
        assert [tuple(row) for row in rows] == [
            (1, "read", 4, "2025-03-02"),
            (2, "reading", None, None),
        ]
    finally:
        await engine.dispose()
        async with admin.connect() as conn:
            await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await admin.dispose()

async def test_0010_backfills_providers_owners_roles_and_names():
    import os
    import subprocess
    import sys

    import sqlalchemy as sa
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine

    from tests.conftest import REQUIRED_ENV, ROOT

    dev_url = make_url(os.environ["DATABASE_URL"])
    name = "bookclub_migration_0010_test"
    admin = create_async_engine(dev_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
    test_url = dev_url.set(database=name)
    env = {
        **os.environ,
        "JWT_SECRET": REQUIRED_ENV["JWT_SECRET"],
        "WEBHOOK_SECRET": REQUIRED_ENV["WEBHOOK_SECRET"],
        "DATABASE_URL": test_url.render_as_string(hide_password=False),
    }
    engine = create_async_engine(test_url)
    try:
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "0009"],
            cwd=ROOT, env=env, check=True, capture_output=True,
        )
        async with engine.begin() as conn:
            await conn.execute(sa.text(
                "INSERT INTO users "
                "(id, tg_user_id, first_name, username, photo_url, language_code) VALUES "
                "(1, 100, 'Ann', 'ann', 'https://t.me/a.jpg', 'ua'), "
                "(2, 200, 'Bob', 'bob', NULL, 'en'), "
                "(3, 300, 'Cat', NULL, NULL, NULL)"
            ))
            await conn.execute(sa.text(
                "INSERT INTO user_settings (user_id, key, value) VALUES "
                "(2, 'display_name', to_jsonb('Bobby'::text))"
            ))
            await conn.execute(sa.text(
                "INSERT INTO clubs (id, title, locale, timezone) VALUES "
                "(1, 'Club One', 'ua', 'Europe/Kyiv'), (2, 'Club Two', 'en', 'UTC')"
            ))
            await conn.execute(sa.text(
                "INSERT INTO club_users "
                "(club_id, user_id, role, dm_allowed, first_seen_at) VALUES "
                "(1, 2, 'member', false, '2025-01-01 00:00:00+00'), "
                "(1, 1, 'admin', true, '2025-02-01 00:00:00+00'), "
                "(1, 3, 'admin', false, '2025-03-01 00:00:00+00'), "
                "(2, 3, 'member', true, '2025-04-01 00:00:00+00')"
            ))
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT, env=env, check=True, capture_output=True,
        )
        async with engine.connect() as conn:
            providers = (await conn.execute(sa.text(
                "SELECT user_id, provider, ext_id, username, photo_url, language_code, "
                "password_hash, verified_at FROM external_providers ORDER BY user_id"
            ))).all()
            users = (await conn.execute(sa.text(
                "SELECT id, first_name FROM users ORDER BY id"
            ))).all()
            owners = (await conn.execute(sa.text(
                "SELECT id, owner_id FROM clubs ORDER BY id"
            ))).all()
            roles = (await conn.execute(sa.text(
                "SELECT club_id, user_id, role, settings FROM club_members "
                "ORDER BY club_id, user_id"
            ))).all()
            display_names = (await conn.execute(sa.text(
                "SELECT count(*) FROM user_settings WHERE key = 'display_name'"
            ))).scalar_one()
        assert [tuple(row) for row in providers] == [
            (1, "telegram", "100", "ann", "https://t.me/a.jpg", "ua", None, None),
            (2, "telegram", "200", "bob", None, "en", None, None),
            (3, "telegram", "300", None, None, None, None, None),
        ]
        assert [tuple(row) for row in users] == [(1, "Ann"), (2, "Bobby"), (3, "Cat")]
        assert [tuple(row) for row in owners] == [(1, 1), (2, 3)]
        assert [(c, u, r) for c, u, r, _ in roles] == [
            (1, 1, "owner"),
            (1, 2, "member"),
            (1, 3, "moderator"),
            (2, 3, "owner"),
        ]
        assert [row[3] for row in roles] == [
            {"dm_allowed": True},
            {"dm_allowed": False},
            {"dm_allowed": False},
            {"dm_allowed": True},
        ]
        assert display_names == 0
    finally:
        await engine.dispose()
        async with admin.connect() as conn:
            await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await admin.dispose()
