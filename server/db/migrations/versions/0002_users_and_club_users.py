"""users and club_users

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tg_user_id", sa.BigInteger(), nullable=False),
        sa.Column("first_name", sa.String(), nullable=False),
        sa.Column("username", sa.String(), nullable=True),
        sa.Column("photo_url", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tg_user_id"),
    )
    op.create_table(
        "club_users",
        sa.Column("club_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(), server_default="member", nullable=False),
        sa.Column("locale", sa.String(), nullable=True),
        sa.Column("dm_allowed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("club_id", "user_id"),
    )

    # One users row per distinct Telegram account, with the newest profile Telegram gave us.
    op.execute(
        """
        INSERT INTO users (tg_user_id, first_name, username, photo_url, created_at)
        SELECT DISTINCT ON (tg_user_id)
               tg_user_id, first_name, username, photo_url, first_seen_at
        FROM members
        ORDER BY tg_user_id, last_seen_at DESC, id DESC
        """
    )
    op.execute(
        """
        CREATE TEMPORARY TABLE _member_user_map ON COMMIT DROP AS
        SELECT m.id AS old_member_id, u.id AS user_id
        FROM members m
        JOIN users u ON u.tg_user_id = m.tg_user_id
        """
    )
    op.execute(
        """
        INSERT INTO club_users
            (club_id, user_id, role, locale, dm_allowed, first_seen_at, last_seen_at)
        SELECT m.club_id, map.user_id, 'member', m.locale, m.dm_allowed,
               m.first_seen_at, m.last_seen_at
        FROM members m
        JOIN _member_user_map map ON map.old_member_id = m.id
        """
    )

    # books.added_by and readings.created_by now point at global users.
    op.drop_constraint("books_added_by_fkey", "books", type_="foreignkey")
    op.execute(
        """
        UPDATE books
        SET added_by = map.user_id
        FROM _member_user_map map
        WHERE map.old_member_id = books.added_by
        """
    )
    op.create_foreign_key("books_added_by_fkey", "books", "users", ["added_by"], ["id"])

    op.drop_constraint("readings_created_by_fkey", "readings", type_="foreignkey")
    op.execute(
        """
        UPDATE readings
        SET created_by = map.user_id
        FROM _member_user_map map
        WHERE map.old_member_id = readings.created_by
        """
    )
    op.create_foreign_key(
        "readings_created_by_fkey", "readings", "users", ["created_by"], ["id"]
    )

    # participations: member_id -> user_id, with the unique key rebuilt on the new column.
    op.drop_constraint("participations_member_id_fkey", "participations", type_="foreignkey")
    op.drop_constraint(
        "participations_reading_id_member_id_key", "participations", type_="unique"
    )
    op.alter_column("participations", "member_id", new_column_name="user_id")
    op.execute(
        """
        UPDATE participations
        SET user_id = map.user_id
        FROM _member_user_map map
        WHERE map.old_member_id = participations.user_id
        """
    )
    op.create_unique_constraint(
        "participations_reading_id_user_id_key",
        "participations",
        ["reading_id", "user_id"],
    )
    op.create_foreign_key(
        "participations_user_id_fkey", "participations", "users", ["user_id"], ["id"]
    )

    # attendance: member_id -> user_id (the primary key follows the renamed column).
    op.drop_constraint("attendance_member_id_fkey", "attendance", type_="foreignkey")
    op.alter_column("attendance", "member_id", new_column_name="user_id")
    op.execute(
        """
        UPDATE attendance
        SET user_id = map.user_id
        FROM _member_user_map map
        WHERE map.old_member_id = attendance.user_id
        """
    )
    op.create_foreign_key("attendance_user_id_fkey", "attendance", "users", ["user_id"], ["id"])

    # wishes: member_id -> user_id (the primary key follows the renamed column).
    op.drop_constraint("wishes_member_id_fkey", "wishes", type_="foreignkey")
    op.alter_column("wishes", "member_id", new_column_name="user_id")
    op.execute(
        """
        UPDATE wishes
        SET user_id = map.user_id
        FROM _member_user_map map
        WHERE map.old_member_id = wishes.user_id
        """
    )
    op.create_foreign_key("wishes_user_id_fkey", "wishes", "users", ["user_id"], ["id"])

    op.drop_table("members")


def downgrade() -> None:
    op.create_table(
        "members",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("club_id", sa.Integer(), nullable=False),
        sa.Column("tg_user_id", sa.BigInteger(), nullable=False),
        sa.Column("first_name", sa.String(), nullable=False),
        sa.Column("username", sa.String(), nullable=True),
        sa.Column("photo_url", sa.String(), nullable=True),
        sa.Column("locale", sa.String(), nullable=True),
        sa.Column("dm_allowed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("club_id", "tg_user_id"),
    )
    op.execute(
        """
        INSERT INTO members
            (club_id, tg_user_id, first_name, username, photo_url, locale, dm_allowed,
             first_seen_at, last_seen_at)
        SELECT cu.club_id, u.tg_user_id, u.first_name, u.username, u.photo_url,
               cu.locale, cu.dm_allowed, cu.first_seen_at, cu.last_seen_at
        FROM club_users cu
        JOIN users u ON u.id = cu.user_id
        ORDER BY cu.club_id, cu.user_id
        """
    )
    op.execute(
        """
        CREATE TEMPORARY TABLE _user_member_map ON COMMIT DROP AS
        SELECT cu.club_id, cu.user_id, m.id AS old_member_id
        FROM club_users cu
        JOIN users u ON u.id = cu.user_id
        JOIN members m ON m.club_id = cu.club_id AND m.tg_user_id = u.tg_user_id
        """
    )

    op.drop_constraint("books_added_by_fkey", "books", type_="foreignkey")
    op.execute(
        """
        UPDATE books
        SET added_by = map.old_member_id
        FROM _user_member_map map
        WHERE map.club_id = books.club_id AND map.user_id = books.added_by
        """
    )
    op.create_foreign_key("books_added_by_fkey", "books", "members", ["added_by"], ["id"])

    op.drop_constraint("readings_created_by_fkey", "readings", type_="foreignkey")
    op.execute(
        """
        UPDATE readings
        SET created_by = map.old_member_id
        FROM _user_member_map map
        WHERE map.club_id = readings.club_id AND map.user_id = readings.created_by
        """
    )
    op.create_foreign_key(
        "readings_created_by_fkey", "readings", "members", ["created_by"], ["id"]
    )

    op.drop_constraint(
        "participations_user_id_fkey", "participations", type_="foreignkey"
    )
    op.drop_constraint(
        "participations_reading_id_user_id_key", "participations", type_="unique"
    )
    op.alter_column("participations", "user_id", new_column_name="member_id")
    op.execute(
        """
        UPDATE participations
        SET member_id = map.old_member_id
        FROM _user_member_map map
        WHERE map.club_id = participations.club_id AND map.user_id = participations.member_id
        """
    )
    op.create_unique_constraint(
        "participations_reading_id_member_id_key",
        "participations",
        ["reading_id", "member_id"],
    )
    op.create_foreign_key(
        "participations_member_id_fkey",
        "participations",
        "members",
        ["member_id"],
        ["id"],
    )

    op.drop_constraint("attendance_user_id_fkey", "attendance", type_="foreignkey")
    op.alter_column("attendance", "user_id", new_column_name="member_id")
    op.execute(
        """
        UPDATE attendance
        SET member_id = map.old_member_id
        FROM _user_member_map map
        WHERE map.club_id = attendance.club_id AND map.user_id = attendance.member_id
        """
    )
    op.create_foreign_key(
        "attendance_member_id_fkey", "attendance", "members", ["member_id"], ["id"]
    )

    op.drop_constraint("wishes_user_id_fkey", "wishes", type_="foreignkey")
    op.alter_column("wishes", "user_id", new_column_name="member_id")
    op.execute(
        """
        UPDATE wishes
        SET member_id = map.old_member_id
        FROM _user_member_map map
        WHERE map.club_id = wishes.club_id AND map.user_id = wishes.member_id
        """
    )
    op.create_foreign_key("wishes_member_id_fkey", "wishes", "members", ["member_id"], ["id"])

    op.drop_table("club_users")
    op.drop_table("users")
