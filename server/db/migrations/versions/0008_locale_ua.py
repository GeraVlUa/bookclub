"""Locale code for Ukrainian is `ua`, not `uk`

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-23

The shipped locale code is `ua` everywhere in the API, settings and club preferences.
Existing rows stored `uk`; rewrite them. Telegram still sends `uk` as its language code,
which `server.i18n.normalize_locale` maps to `ua` at the edge.
"""

from alembic import op


revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE clubs SET locale = 'ua' WHERE locale = 'uk'")
    op.execute(
        """
        UPDATE user_settings
        SET value = to_jsonb('ua'::text)
        WHERE key = 'locale' AND value = to_jsonb('uk'::text)
        """
    )


def downgrade() -> None:
    op.execute("UPDATE clubs SET locale = 'uk' WHERE locale = 'ua'")
    op.execute(
        """
        UPDATE user_settings
        SET value = to_jsonb('uk'::text)
        WHERE key = 'locale' AND value = to_jsonb('ua'::text)
        """
    )
