"""Notes belong to an author and a book; keep the raw page/percent anchor

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-23

A note is no longer tied to one participation: it belongs to `(user_id, book_id)` so it
survives across parallel readings and both clubs once a book is shared by id, and so the
shelf can hold thoughts without a club reading. `club_id` stays as the origin club.
`raw_value` and `raw_unit` record what she actually typed (a page or a percentage with two
decimals); `pct` remains the canonical 0..100 position the spoiler rule compares against.
Existing notes (none shipped yet, but migrated honestly) become percent-anchored notes.
"""

from alembic import op
import sqlalchemy as sa


revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


note_unit = sa.Enum("page", "percent", name="note_unit")


def upgrade() -> None:
    note_unit.create(op.get_bind(), checkfirst=True)
    op.add_column("notes", sa.Column("user_id", sa.Integer(), nullable=True))
    op.add_column("notes", sa.Column("book_id", sa.Integer(), nullable=True))
    op.add_column(
        "notes",
        sa.Column("raw_value", sa.Numeric(precision=12, scale=2), nullable=True),
    )
    op.add_column(
        "notes",
        sa.Column("raw_unit", note_unit, nullable=True),
    )
    op.add_column(
        "notes",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
    )

    # Existing rows hang off a participation: recover the author and the book from it.
    op.execute(
        """
        UPDATE notes n
        SET user_id = p.user_id,
            book_id = r.book_id,
            raw_value = n.pct,
            raw_unit = 'percent'::note_unit,
            updated_at = n.created_at
        FROM participations p
        JOIN readings r ON r.id = p.reading_id
        WHERE n.participation_id = p.id
        """
    )
    # A note whose participation vanished cannot exist (FK); keep the migration strict.
    op.execute("DELETE FROM notes WHERE user_id IS NULL OR book_id IS NULL")

    op.alter_column("notes", "user_id", nullable=False)
    op.alter_column("notes", "book_id", nullable=False)
    op.alter_column("notes", "raw_value", nullable=False)
    op.alter_column("notes", "raw_unit", nullable=False)
    op.alter_column("notes", "updated_at", nullable=False)

    op.drop_constraint("notes_participation_id_fkey", "notes", type_="foreignkey")
    op.drop_column("notes", "participation_id")
    op.create_foreign_key(
        "notes_user_id_fkey", "notes", "users", ["user_id"], ["id"]
    )
    op.create_foreign_key(
        "notes_book_id_fkey",
        "notes",
        "books",
        ["book_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        "notes_raw_value_nonnegative", "notes", "raw_value >= 0"
    )
    op.create_index("ix_notes_book_pct", "notes", ["book_id", "pct"])
    op.create_index("ix_notes_user_book", "notes", ["user_id", "book_id"])


def downgrade() -> None:
    op.drop_index("ix_notes_user_book", table_name="notes")
    op.drop_index("ix_notes_book_pct", table_name="notes")
    op.drop_constraint("notes_raw_value_nonnegative", "notes", type_="check")
    op.drop_constraint("notes_book_id_fkey", "notes", type_="foreignkey")
    op.drop_constraint("notes_user_id_fkey", "notes", type_="foreignkey")

    op.add_column(
        "notes", sa.Column("participation_id", sa.Integer(), nullable=True)
    )
    # Reattach to the author's first participation in a reading of the book.
    op.execute(
        """
        UPDATE notes n
        SET participation_id = (
            SELECT p.id
            FROM participations p
            JOIN readings r ON r.id = p.reading_id
            WHERE p.user_id = n.user_id AND r.book_id = n.book_id
            ORDER BY p.id
            LIMIT 1
        )
        """
    )
    op.execute("DELETE FROM notes WHERE participation_id IS NULL")
    op.alter_column("notes", "participation_id", nullable=False)
    op.create_foreign_key(
        "notes_participation_id_fkey",
        "notes",
        "participations",
        ["participation_id"],
        ["id"],
    )

    op.drop_column("notes", "updated_at")
    op.drop_column("notes", "raw_unit")
    op.drop_column("notes", "raw_value")
    op.drop_column("notes", "book_id")
    op.drop_column("notes", "user_id")
    note_unit.drop(op.get_bind(), checkfirst=True)
