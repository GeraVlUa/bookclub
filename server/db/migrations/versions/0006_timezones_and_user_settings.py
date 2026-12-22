"""timezones, user_settings, users.language_code; drop club_users.locale

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-22

Time zones are a small dictionary table so only the supported three can be chosen. User
preferences are a global key-value table with JSON values (locale, timezone, display_name);
the old club-scoped `club_users.locale` moves there, one value per user, and is dropped.
`users.language_code` keeps Telegram's own language as the fallback between the user's
setting and the club's language.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


TIMEZONES = ("UTC", "Europe/Kyiv", "Europe/Berlin")


def upgrade() -> None:
    op.create_table(
        "timezones",
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("name"),
    )
    timezones = sa.table("timezones", sa.column("name", sa.String))
    op.bulk_insert(timezones, [{"name": name} for name in TIMEZONES])

    op.create_table(
        "user_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "key"),
    )

    op.add_column("users", sa.Column("language_code", sa.String(), nullable=True))

    # Carry an existing per-member language into the user's own settings. If she had a
    # language in more than one club, the oldest membership wins.
    op.execute(
        """
        INSERT INTO user_settings (user_id, key, value)
        SELECT DISTINCT ON (user_id) user_id, 'locale', to_jsonb(locale)
        FROM club_users
        WHERE locale IS NOT NULL
        ORDER BY user_id, first_seen_at, club_id
        ON CONFLICT (user_id, key) DO NOTHING
        """
    )
    op.drop_column("club_users", "locale")


def downgrade() -> None:
    op.add_column("club_users", sa.Column("locale", sa.String(), nullable=True))
    op.execute(
        """
        UPDATE club_users cu
        SET locale = s.value #>> '{}'
        FROM user_settings s
        WHERE s.user_id = cu.user_id AND s.key = 'locale'
        """
    )
    op.drop_column("users", "language_code")
    op.drop_table("user_settings")
    op.drop_table("timezones")
