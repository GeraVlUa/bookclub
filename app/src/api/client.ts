import createClient from "openapi-fetch";
import type { paths } from "./types";

// A plain typed transport. The session JWT is issued by POST /api/session/club (or /api/clubs
// when creating one) from initData, sent once per app entry; whoever obtains it hands it over
// with setSessionToken.
let sessionToken: string | null = null;

/** Set the session JWT, or pass null to clear it. */
export function setSessionToken(token: string | null): void {
  sessionToken = token;
}

// A session can end after it opened: the token lasts hours, and membership is re-checked on
// every request (a removed membership answers 401). The client only notices and reports; the
// session owner decides what the person sees. A 403 is never a lost session: it means "not
// allowed" (not an admin, not an admin of that group), not "you are no longer a member".
type SessionLostHandler = (status: 401) => void;
let onSessionLost: SessionLostHandler | null = null;

/** Register who hears that the open session is no longer usable, or pass null to stop listening. */
export function setSessionLostHandler(handler: SessionLostHandler | null): void {
  onSessionLost = handler;
}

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
    // The session-opening requests answer for themselves (session.tsx maps their status to a
    // screen); reporting them here would loop. With no token there is no session to lose.
    const opensSession =
      path === "/api/session" ||
      path === "/api/session/club" ||
      path === "/api/clubs" ||
      path === "/api/clubs/join";
    if (opensSession || sessionToken === null) return;
    if (response.status === 401) {
      // The token is unusable or its member is gone: nothing she does will change that.
      onSessionLost?.(401);
    }
    // Nothing is returned: the caller still gets the response and handles its own status.
  },
});

/** Typed GET/POST/PATCH bound to the generated `paths`. Never hand-write request shapes. */
export const api = {
  get: client.GET,
  post: client.POST,
  patch: client.PATCH,
  del: client.DELETE,
};
