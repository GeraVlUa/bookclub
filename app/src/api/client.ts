import createClient from "openapi-fetch";
import type { paths } from "./types";

// A plain typed transport. The session JWT is issued by POST /api/session (from initData, sent
// once per app entry); whoever obtains it hands it over with setSessionToken.
let sessionToken: string | null = null;

/** Set the session JWT, or pass null to clear it. */
export function setSessionToken(token: string | null): void {
  sessionToken = token;
  forbiddenStreak = 0;
}

// A session can end after it opened: the token lasts hours, and the server re-checks group
// membership on every request. The client only notices and reports; the session owner decides
// what the person sees.
type SessionLostHandler = (status: 401 | 403) => void;
let onSessionLost: SessionLostHandler | null = null;

/** Register who hears that the open session is no longer usable, or pass null to stop listening. */
export function setSessionLostHandler(handler: SessionLostHandler | null): void {
  onSessionLost = handler;
}

/**
 * Consecutive 403s from ordinary endpoints. One is not enough to end a session: the server also
 * answers 403 when Telegram could not be reached to check membership (it fails closed), and a
 * blip must not throw a working member out. Two in a row, with no success between, is not a blip.
 */
let forbiddenStreak = 0;
const FORBIDDEN_LIMIT = 2;

const client = createClient<paths>({ baseUrl: window.location.origin });

client.use({
  onRequest({ request }) {
    if (sessionToken) {
      request.headers.set("Authorization", `Bearer ${sessionToken}`);
    }
    return request;
  },
});

client.use({
  onResponse({ request, response }) {
    const path = new URL(request.url).pathname;
    // The session-opening request answers for itself (session.tsx maps its status to a screen);
    // reporting it here would loop. With no token there is no session to lose.
    if (path === "/api/session" || sessionToken === null) return;
    if (response.ok) {
      forbiddenStreak = 0;
    } else if (response.status === 401) {
      // The token is unusable or its member is gone: nothing she does will change that.
      onSessionLost?.(401);
    } else if (response.status === 403 && !path.startsWith("/api/admin/")) {
      // Admin endpoints also answer 403 for "not an admin", which says nothing about the session.
      forbiddenStreak += 1;
      if (forbiddenStreak >= FORBIDDEN_LIMIT) onSessionLost?.(403);
    }
    // Nothing is returned: the caller still gets the response and handles its own status.
  },
});

/** Typed GET/POST bound to the generated `paths`. Never hand-write request shapes. */
export const api = {
  get: client.GET,
  post: client.POST,
};
