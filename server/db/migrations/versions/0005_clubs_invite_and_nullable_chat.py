"""clubs: nullable tg_chat_id + invite_code; chat_installations loses club_id

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22

The club is created by a user in the mini app and exists without a group: `tg_chat_id` becomes
nullable and the group link happens later (admin picks one of the chats the bot is present in).
`invite_code` is the bearer capability behind the join link. The installation registry no longer
carries `club_id` — the link lives on the club alone, so one chat maps to at most one club via
the existing unique constraint on `clubs.tg_chat_id`.
"""

from alembic import op
import sqlalchemy as sa


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "clubs",
        sa.Column("invite_code", sa.String(), nullable=True),
    )
    op.create_unique_constraint("clubs_invite_code_key", "clubs", ["invite_code"])
    op.alter_column(
        "clubs",
        "tg_chat_id",
        existing_type=sa.BigInteger(),
        nullable=True,
    )

    op.drop_constraint(
        "chat_installations_club_id_fkey", "chat_installations", type_="foreignkey"
    )
    op.drop_constraint(
        "chat_installations_club_id_key", "chat_installations", type_="unique"
    )
    op.drop_column("chat_installations", "club_id")


def downgrade() -> None:
    op.add_column(
        "chat_installations",
        sa.Column("club_id", sa.Integer(), nullable=True),
    )
    op.create_unique_constraint(
        "chat_installations_club_id_key", "chat_installations", ["club_id"]
    )
    op.create_foreign_key(
        "chat_installations_club_id_fkey",
        "chat_installations",
        "clubs",
        ["club_id"],
        ["id"],
    )

    op.alter_column(
        "clubs",
        "tg_chat_id",
        existing_type=sa.BigInteger(),
        nullable=False,
    )
    op.drop_constraint("clubs_invite_code_key", "clubs", type_="unique")
    op.drop_column("clubs", "invite_code")
