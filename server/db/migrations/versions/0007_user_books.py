"""user_books: a member's private shelf; drop wishes

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-23

The shelf keeps `books` as the book catalogue and adds the `user_books` relation: one row per
(user, book) in a club, with status read / reading / own, an optional 1..5 rating and the date
a read book was finished. Club readings sync into it on join and finish, so existing
participations are backfilled here. The old `wishes` table was never exposed by an endpoint
and is replaced by the `own` shelf status.
"""

from alembic import op
import sqlalchemy as sa


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_books",
        sa.Column("club_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("read", "reading", "own", name="shelf_status"),
            server_default="own",
            nullable=False,
        ),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("finished_on", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "rating IS NULL OR rating BETWEEN 1 AND 5",
            name="user_books_rating_range",
        ),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"]),
        sa.PrimaryKeyConstraint("club_id", "user_id", "book_id"),
    )
    op.create_index(
        "ix_user_books_club_user_status",
        "user_books",
        ["club_id", "user_id", "status"],
    )

    # Existing participations become shelf entries: joined-but-open is "reading"; finished is
    # "read" with the finish date converted to the club's own time zone and the rating kept.
    op.execute(
        """
        INSERT INTO user_books
            (club_id, user_id, book_id, status, rating, finished_on, created_at, updated_at)
        SELECT DISTINCT ON (p.club_id, p.user_id, r.book_id)
            p.club_id,
            p.user_id,
            r.book_id,
            CASE WHEN p.finished_at IS NOT NULL
                 THEN 'read'::shelf_status
                 ELSE 'reading'::shelf_status
            END,
            p.rating,
            CASE WHEN p.finished_at IS NOT NULL
                 THEN (p.finished_at AT TIME ZONE c.timezone)::date
                 ELSE NULL
            END,
            p.joined_at,
            COALESCE(p.finished_at, p.joined_at)
        FROM participations p
        JOIN readings r ON r.id = p.reading_id AND r.club_id = p.club_id
        JOIN clubs c ON c.id = p.club_id
        WHERE r.status <> 'cancelled'
        ORDER BY p.club_id, p.user_id, r.book_id,
                 (p.finished_at IS NOT NULL) DESC,
                 p.finished_at DESC NULLS LAST,
                 p.id DESC
        """
    )

    op.drop_table("wishes")


def downgrade() -> None:
    op.create_table(
        "wishes",
        sa.Column("club_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"]),
        sa.PrimaryKeyConstraint("club_id", "user_id", "book_id"),
    )
    op.drop_index("ix_user_books_club_user_status", table_name="user_books")
    op.drop_table("user_books")
    sa.Enum(name="shelf_status").drop(op.get_bind(), checkfirst=True)
