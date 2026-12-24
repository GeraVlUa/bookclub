"""External providers, club roles/ownership, browser auth sessions and tokens

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-23

Telegram identity moves out of `users` into `external_providers` (`provider`, `ext_id`),
alongside email/password identities. Club roles become explicit (`owner|moderator|member`)
on `club_members`, the club creator is stored as `clubs.owner_id`, and Telegram no longer
decides admin rights. Refresh sessions and one-time email/linking tokens get their own tables.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- users become provider-neutral -----------------------------------------------------
    op.add_column("users", sa.Column("last_name", sa.String(), nullable=True))
    op.add_column(
        "users",
        sa.Column("tokens_valid_after", sa.DateTime(timezone=True), nullable=True),
    )
    # A chosen display name is no longer a separate setting: it becomes the user's first name.
    # Splitting one string into first/last automatically would invent a boundary nobody chose.
    op.execute(
        """
        UPDATE users u
        SET first_name = trim(s.value #>> '{}')
        FROM user_settings s
        WHERE s.user_id = u.id
          AND s.key = 'display_name'
          AND jsonb_typeof(s.value) = 'string'
          AND trim(s.value #>> '{}') <> ''
        """
    )
    op.execute("DELETE FROM user_settings WHERE key = 'display_name'")

    op.create_table(
        "external_providers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("ext_id", sa.String(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("username", sa.String(), nullable=True),
        sa.Column("photo_url", sa.String(), nullable=True),
        sa.Column("language_code", sa.String(), nullable=True),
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
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "ext_id"),
        sa.UniqueConstraint("user_id", "provider"),
        sa.CheckConstraint("provider IN ('telegram', 'email')", name="external_providers_provider_valid"),
    )

    # Move every existing Telegram identity to the provider table before dropping the columns.
    op.execute(
        """
        INSERT INTO external_providers
            (user_id, provider, ext_id, username, photo_url, language_code, created_at, updated_at)
        SELECT id, 'telegram', tg_user_id::text, username, photo_url, language_code,
               COALESCE(created_at, now()), now()
        FROM users
        """
    )
    op.drop_column("users", "tg_user_id")
    op.drop_column("users", "username")
    op.drop_column("users", "photo_url")
    op.drop_column("users", "language_code")
    op.drop_column("users", "role")
    op.drop_column("users", "is_club_creator")

    # --- club ownership and explicit roles --------------------------------------------------
    op.add_column("clubs", sa.Column("owner_id", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE clubs c
        SET owner_id = (
            SELECT cu.user_id
            FROM club_users cu
            WHERE cu.club_id = c.id
            ORDER BY (cu.role = 'admin') DESC, cu.first_seen_at, cu.user_id
            LIMIT 1
        )
        """
    )
    ownerless = [
        row[0]
        for row in op.get_bind().execute(
            sa.text("SELECT id FROM clubs WHERE owner_id IS NULL ORDER BY id")
        )
    ]
    if ownerless:
        raise RuntimeError(
            "cannot migrate clubs without a member to own them: "
            f"clubs {ownerless} have no club_users rows; assign an owner before retrying"
        )
    op.alter_column("clubs", "owner_id", nullable=False)
    op.create_foreign_key("clubs_owner_id_fkey", "clubs", "users", ["owner_id"], ["id"])

    op.rename_table("club_users", "club_members")
    op.execute("ALTER TABLE club_members RENAME CONSTRAINT club_users_pkey TO club_members_pkey")
    op.execute(
        "ALTER TABLE club_members RENAME CONSTRAINT club_users_club_id_fkey TO club_members_club_id_fkey"
    )
    op.execute(
        "ALTER TABLE club_members RENAME CONSTRAINT club_users_user_id_fkey TO club_members_user_id_fkey"
    )
    op.execute("ALTER TABLE club_members RENAME COLUMN first_seen_at TO created_at")
    op.execute("ALTER TABLE club_members RENAME COLUMN last_seen_at TO updated_at")
    op.add_column(
        "club_members",
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.execute(
        """
        UPDATE club_members
        SET settings = jsonb_build_object('dm_allowed', dm_allowed)
        """
    )
    op.drop_column("club_members", "dm_allowed")

    # Old `admin` rows: the owner chosen above becomes owner, any other admins become
    # moderators; anything unexpected is an ordinary member.
    op.execute("UPDATE club_members SET role = 'moderator' WHERE role = 'admin'")
    op.execute(
        """
        UPDATE club_members cm
        SET role = 'owner'
        FROM clubs c
        WHERE c.id = cm.club_id AND c.owner_id = cm.user_id
        """
    )
    op.execute(
        "UPDATE club_members SET role = 'member' "
        "WHERE role NOT IN ('owner', 'moderator', 'member')"
    )
    op.create_check_constraint(
        "club_members_role_valid",
        "club_members",
        "role IN ('owner', 'moderator', 'member')",
    )

    # --- refresh sessions and one-time tokens ---------------------------------------------
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_table(
        "auth_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=True),
        sa.Column("ext_id", sa.String(), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
        sa.CheckConstraint(
            "purpose IN ('verify_email', 'reset_password', 'link_email', 'link_telegram')",
            name="auth_tokens_purpose_valid",
        ),
    )
    op.create_index("ix_auth_tokens_purpose_ext", "auth_tokens", ["purpose", "ext_id"])
    op.create_index("ix_auth_sessions_user_expires", "auth_sessions", ["user_id", "expires_at"])


def downgrade() -> None:
    op.drop_table("auth_tokens")
    op.drop_table("auth_sessions")

    op.drop_constraint("club_members_role_valid", "club_members", type_="check")
    op.add_column(
        "club_members",
        sa.Column("dm_allowed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.execute(
        "UPDATE club_members SET dm_allowed = COALESCE((settings->>'dm_allowed')::boolean, false)"
    )
    op.drop_column("club_members", "settings")
    op.execute("ALTER TABLE club_members RENAME COLUMN updated_at TO last_seen_at")
    op.execute("ALTER TABLE club_members RENAME COLUMN created_at TO first_seen_at")
    op.execute("UPDATE club_members SET role = 'admin' WHERE role = 'owner'")
    op.execute("UPDATE club_members SET role = 'member' WHERE role = 'moderator'")
    op.execute(
        "ALTER TABLE club_members RENAME CONSTRAINT club_members_user_id_fkey TO club_users_user_id_fkey"
    )
    op.execute(
        "ALTER TABLE club_members RENAME CONSTRAINT club_members_club_id_fkey TO club_users_club_id_fkey"
    )
    op.execute("ALTER TABLE club_members RENAME CONSTRAINT club_members_pkey TO club_users_pkey")
    op.rename_table("club_members", "club_users")

    op.drop_constraint("clubs_owner_id_fkey", "clubs", type_="foreignkey")
    op.drop_column("clubs", "owner_id")

    op.add_column("users", sa.Column("role", sa.String(), server_default="member", nullable=False))
    op.add_column(
        "users",
        sa.Column("is_club_creator", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.add_column("users", sa.Column("language_code", sa.String(), nullable=True))
    op.add_column("users", sa.Column("photo_url", sa.String(), nullable=True))
    op.add_column("users", sa.Column("username", sa.String(), nullable=True))
    op.add_column("users", sa.Column("tg_user_id", sa.BigInteger(), nullable=True))
    op.execute(
        """
        UPDATE users u
        SET tg_user_id = ep.ext_id::bigint,
            username = ep.username,
            photo_url = ep.photo_url,
            language_code = ep.language_code
        FROM external_providers ep
        WHERE ep.user_id = u.id AND ep.provider = 'telegram'
        """
    )
    op.alter_column("users", "tg_user_id", nullable=False)
    op.create_unique_constraint("users_tg_user_id_key", "users", ["tg_user_id"])
    op.drop_table("external_providers")
    op.drop_column("users", "tokens_valid_after")
    op.drop_column("users", "last_name")
