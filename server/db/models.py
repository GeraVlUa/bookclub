"""Schema of design doc section 7.2.

Club-scoped tables carry club_id. The deliberate global exceptions are `users`,
`external_providers`, `timezones`, `user_settings`, `auth_sessions`, `auth_tokens` and
`chat_installations`; identity and browser sessions are not scoped to one club.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

RAW_UNITS = ("page", "percent", "minutes")
NOTE_UNITS = ("page", "percent")
READING_STATUSES = ("planned", "active", "finished", "cancelled")
ATTENDANCE_STATES = ("going", "maybe", "no")
SHELF_STATUSES = ("read", "reading", "own")
CLUB_ROLES = ("owner", "moderator", "member")
PROVIDERS = ("telegram", "email")


class Base(DeclarativeBase):
    pass


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Club(Base):
    """A book club, created by a user in the mini app.

    A club exists on its own: `tg_chat_id` is null until its owner links it to a group the bot
    is present in; the link carries announcements, while app access and rights come from
    `club_members` and `owner_id`. `invite_code` is the bearer capability behind the join link
    `https://t.me/<bot>/<app>?startapp=join_<invite_code>` and `https://<host>/?join=<code>`.
    """

    __tablename__ = "clubs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Null until the club is linked to a group; one chat maps to at most one club.
    tg_chat_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    title: Mapped[str] = mapped_column(String)
    # The creator/owner of the club.
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Bearer capability for the invite link; generated on creation, unique per club.
    invite_code: Mapped[str | None] = mapped_column(String, unique=True)
    locale: Mapped[str] = mapped_column(String, server_default="en")
    # IANA name, used to render discussion times.
    timezone: Mapped[str] = mapped_column(String, server_default="UTC")
    created_at: Mapped[datetime] = _created_at()


class ChatInstallation(Base):
    """A Telegram group the bot was added to.

    Purely the bot's presence registry: it exists so the mini app can offer "link this club to a
    group" from the chats the bot is actually in, and so announcements have a target. The link
    itself lives on `clubs.tg_chat_id`. The row survives the bot being removed (`removed_at` is
    set) so that adding it back is silent and instant.
    """

    __tablename__ = "chat_installations"

    id: Mapped[int] = mapped_column(primary_key=True)
    tg_chat_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    title: Mapped[str] = mapped_column(String)
    installed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class User(Base):
    """A person, global across clubs. Identities are rows in `external_providers`."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str] = mapped_column(String)
    last_name: Mapped[str | None] = mapped_column(String)
    # Signatures issued before this instant are refused (password reset logs every device out).
    tokens_valid_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class ExternalProvider(Base):
    """One sign-in identity linked to a user: Telegram or email/password.

    A user may have at most one identity per provider, so a Telegram account and an email
    account can belong to the same `users.id` without merging two different people.
    `ext_id` is the Telegram numeric id as text, or the normalised lowercase email.
    """

    __tablename__ = "external_providers"
    __table_args__ = (
        UniqueConstraint("provider", "ext_id"),
        UniqueConstraint("user_id", "provider"),
        CheckConstraint(
            "provider IN ('telegram', 'email')", name="external_providers_provider_valid"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String)
    ext_id: Mapped[str] = mapped_column(String)
    password_hash: Mapped[str | None] = mapped_column(String)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    username: Mapped[str | None] = mapped_column(String)
    photo_url: Mapped[str | None] = mapped_column(String)
    language_code: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Timezone(Base):
    """The time zones a club or a user may choose. Seeded with the three we support."""

    __tablename__ = "timezones"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)


class UserSetting(Base):
    """A user's own preferences, global across clubs. Values are JSON so a future setting
    can hold more than a string. Known keys: locale, timezone."""

    __tablename__ = "user_settings"
    __table_args__ = (UniqueConstraint("user_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    key: Mapped[str] = mapped_column(String)
    value: Mapped[object] = mapped_column(JSONB)


class ClubMember(Base):
    """A person's membership in one club, with her role and club-scoped settings."""

    __tablename__ = "club_members"
    __table_args__ = (
        CheckConstraint(
            "role IN ('owner', 'moderator', 'member')", name="club_members_role_valid"
        ),
    )

    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String, server_default="member")
    # Club-scoped JSON settings, including `dm_allowed` (default false).
    settings: Mapped[dict] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AuthSession(Base):
    """A browser refresh session. The cookie carries an opaque token; only its hash is stored."""

    __tablename__ = "auth_sessions"
    __table_args__ = (Index("ix_auth_sessions_user_expires", "user_id", "expires_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AuthToken(Base):
    """One-time email/Telegram linking token, with an optional 6-digit code."""

    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('verify_email', 'reset_password', 'link_email', 'link_telegram')",
            name="auth_tokens_purpose_valid",
        ),
        Index("ix_auth_tokens_purpose_ext", "purpose", "ext_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(String)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    code_hash: Mapped[str | None] = mapped_column(String(64))
    ext_id: Mapped[str | None] = mapped_column(String)
    payload: Mapped[dict | None] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    title: Mapped[str] = mapped_column(String)
    author: Mapped[str | None] = mapped_column(String)
    pages: Mapped[int | None] = mapped_column()
    cover_mime: Mapped[str | None] = mapped_column(String)
    cover_bytes: Mapped[bytes | None] = mapped_column(LargeBinary)
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()


class Reading(Base):
    __tablename__ = "readings"

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id"))
    # Plain text ("Group A"); tells parallel readings apart.
    group_label: Mapped[str | None] = mapped_column(String)
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    discussion_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        Enum(*READING_STATUSES, name="reading_status"), server_default="planned"
    )
    announce_message_id: Mapped[int | None] = mapped_column(BigInteger)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()


class Participation(Base):
    __tablename__ = "participations"
    __table_args__ = (UniqueConstraint("reading_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    reading_id: Mapped[int] = mapped_column(ForeignKey("readings.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rating: Mapped[int | None] = mapped_column()


class Progress(Base):
    """Append-only log; the current position is the latest row."""

    __tablename__ = "progress"
    __table_args__ = (CheckConstraint("pct BETWEEN 0 AND 100", name="progress_pct_range"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    participation_id: Mapped[int] = mapped_column(ForeignKey("participations.id"))
    # Canonical position in the book, 0..100.
    pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    # What the person actually typed.
    raw_value: Mapped[Decimal] = mapped_column(Numeric)
    raw_unit: Mapped[str] = mapped_column(Enum(*RAW_UNITS, name="raw_unit"))
    created_at: Mapped[datetime] = _created_at()


class Note(Base):
    """A thought anchored to a position in a book, written by one member.

    Notes belong to `(user_id, book_id)`, not to one participation: the same book's thoughts
    follow her across parallel readings, both clubs (once a book is shared by id) and her
    private shelf. `club_id` records where it was written; visibility is decided by the book
    and her progress, never by the origin club. `pct` is the canonical position for the
    spoiler rule; `raw_value`/`raw_unit` keep what she actually typed (a page or a percent).
    """

    __tablename__ = "notes"
    __table_args__ = (
        CheckConstraint("pct BETWEEN 0 AND 100", name="notes_pct_range"),
        CheckConstraint("raw_value >= 0", name="notes_raw_value_nonnegative"),
        Index("ix_notes_book_pct", "book_id", "pct"),
        Index("ix_notes_user_book", "user_id", "book_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Where it was written, for attribution and the club-scoped table rule.
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    book_id: Mapped[int] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE")
    )
    # Position in the book the note is anchored to; the spoiler rule compares against it.
    pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    # What she actually typed: a page number or a percentage (up to two decimals).
    raw_value: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    raw_unit: Mapped[str] = mapped_column(Enum(*NOTE_UNITS, name="note_unit"))
    body: Mapped[str] = mapped_column(Text)
    # A note to self, visible only to its author.
    is_private: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Attendance(Base):
    __tablename__ = "attendance"

    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), primary_key=True)
    reading_id: Mapped[int] = mapped_column(ForeignKey("readings.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    # Said in advance.
    state: Mapped[str] = mapped_column(Enum(*ATTENDANCE_STATES, name="attendance_state"))
    # Set by an admin after the discussion.
    attended: Mapped[bool | None] = mapped_column(Boolean)


class UserBook(Base):
    """One book on one member's personal shelf.

    The shelf is private to `user_id` and scoped to the club: another member of the same club
    cannot list it or read its statistics. A club reading's book is synced onto the shelf when
    she joins and when she finishes it (server/db/queries/readings.py and progress.py).

    `status`: read (finished), reading (under way), own (owned, not started). A `read` entry's
    `finished_on` is what puts it in a year of statistics; `rating` is optional, 1–5 kisses.
    """

    __tablename__ = "user_books"
    __table_args__ = (
        CheckConstraint(
            "rating IS NULL OR rating BETWEEN 1 AND 5",
            name="user_books_rating_range",
        ),
        Index("ix_user_books_club_user_status", "club_id", "user_id", "status"),
    )

    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id"), primary_key=True)
    status: Mapped[str] = mapped_column(
        Enum(*SHELF_STATUSES, name="shelf_status"), server_default="own"
    )
    rating: Mapped[int | None] = mapped_column()
    finished_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
