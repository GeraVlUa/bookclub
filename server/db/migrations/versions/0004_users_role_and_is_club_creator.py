"""users.role and users.is_club_creator

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-22
"""

from alembic import op
import sqlalchemy as sa


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # `role` on the global user: display-only for now, carried over from the model.
    op.add_column(
        "users",
        sa.Column("role", sa.String(), server_default="member", nullable=False),
    )
    # The gate on club creation. Defaults to true: the gate exists but is open to everyone for
    # now; revoke per user by setting the flag false.
    op.add_column(
        "users",
        sa.Column(
            "is_club_creator",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "is_club_creator")
    op.drop_column("users", "role")
