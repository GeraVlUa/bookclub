"""Club roles and the permissions they carry.

Rights come only from the caller's `club_members.role`, never from Telegram: Telegram is
consulted only to confirm that a linked Telegram account administers the group being linked
to a club (`club.group.link`). A club creator is its `owner`; invitees enter as `member`.
"""

from collections.abc import Mapping

ROLES = ("owner", "moderator", "member")

SETTINGS_READ = "club.settings.read"
SETTINGS_MANAGE = "club.settings.manage"
MEMBERS_MANAGE = "club.members.manage"
GROUP_LINK = "club.group.link"
BOOKS_MANAGE = "club.books.manage"
READINGS_MANAGE = "club.readings.manage"
READINGS_ANNOUNCE = "club.readings.announce"

ALL_PERMISSIONS = (
    SETTINGS_READ,
    SETTINGS_MANAGE,
    MEMBERS_MANAGE,
    GROUP_LINK,
    BOOKS_MANAGE,
    READINGS_MANAGE,
    READINGS_ANNOUNCE,
)

MEMBER_PERMISSIONS: tuple[str, ...] = ()

MODERATOR_PERMISSIONS = (
    SETTINGS_READ,
    SETTINGS_MANAGE,
    BOOKS_MANAGE,
    READINGS_MANAGE,
    READINGS_ANNOUNCE,
)

ROLE_PERMISSIONS: Mapping[str, tuple[str, ...]] = {
    "owner": ALL_PERMISSIONS,
    "moderator": MODERATOR_PERMISSIONS,
    "member": MEMBER_PERMISSIONS,
}


def permissions_for(role: str) -> tuple[str, ...]:
    return ROLE_PERMISSIONS.get(role, ())


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, ())
