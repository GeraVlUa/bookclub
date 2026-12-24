import type { components } from "./api/types";
import type { SessionValue } from "./session";

export type UserOut = components["schemas"]["UserOut"];
export type ClubOut = components["schemas"]["ClubOut"];
export type ReadySession = Extract<SessionValue, { status: "ready" }>;

export const ALL_PERMISSIONS = [
  "club.settings.read",
  "club.settings.manage",
  "club.members.manage",
  "club.group.link",
  "club.books.manage",
  "club.readings.manage",
  "club.readings.announce",
];

export const MODERATOR_PERMISSIONS = [
  "club.settings.read",
  "club.settings.manage",
  "club.books.manage",
  "club.readings.manage",
  "club.readings.announce",
];

export const MEMBER_PERMISSIONS: string[] = [];

export function testUser(over: Partial<UserOut> = {}): UserOut {
  return { id: 7, first_name: "Natalia", last_name: null, username: null, photo_url: null, ...over };
}

export function testClub(over: Partial<ClubOut> = {}): ClubOut {
  return {
    id: 1,
    title: "Gossip Club",
    locale: "en",
    timezone: "Europe/Kyiv",
    owner_id: 7,
    tg_chat_id: null,
    ...over,
  };
}

/**
 * A ready session with the given role's permissions. Tests pass what they care about
 * (`{ role: "moderator" }`, `{ permissions: [...] }`, a different user or club) and get a valid
 * session back without repeating the whole shape.
 */
export function readySession(over: Partial<ReadySession> = {}): ReadySession {
  const role = over.role ?? "owner";
  const permissions =
    over.permissions ??
    (role === "owner" ? ALL_PERMISSIONS : role === "moderator" ? MODERATOR_PERMISSIONS : MEMBER_PERMISSIONS);
  const base: ReadySession = {
    status: "ready",
    user: testUser(),
    club: testClub(),
    clubs: [testClub()],
    role,
    permissions,
    can: (permission: string) => permissions.includes(permission),
    locale: "en",
    timezone: "Europe/Kyiv",
    error: null,
    retry: () => {},
    switchClub: async () => false,
    openChooser: () => {},
    createClub: async () => ({ ok: false }),
    applySettings: () => {},
    refreshClubSession: async () => true,
    logout: async () => {},
  };
  const merged = {...base, ...over};
  // `can` always answers from the effective permission list, even when `over` changed the role.
  const effective = merged.permissions ?? permissions;
  return {...merged, permissions: effective, can: (permission: string) => effective.includes(permission)};
}
