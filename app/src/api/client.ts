import createClient from "openapi-fetch";
import type { paths } from "./types";

// A plain typed transport. The access JWT is user-only and lasts seven days; it lives in browser
// storage so a browser session survives a reload, and inside Telegram it is simply replaced by a
// fresh one on every launch. Club context rides along as `X-Club-Id` on every request while a
// club is open; the JWT itself never carries a club.
//
// A 401 on anything but the auth endpoints themselves means the access token expired: the client
// calls POST /api/auth/refresh once (its HttpOnly cookie rotates the pair) and retries the failed
// request with the new token. Only when that fails does it report the session as lost.
const TOKEN_KEY = "bookclub.token";
const REFRESH_PATH = "/api/auth/refresh";

function readStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null; // storage can be unavailable (private mode); the session then lives in memory
  }
}

let sessionToken: string | null = readStoredToken();
let clubId: number | null = null;

/** Set the access JWT (and store it for the next launch), or pass null to sign out. */
export function setSessionToken(token: string | null): void {
  sessionToken = token;
  try {
    if (token === null) window.localStorage.removeItem(TOKEN_KEY);
    else window.localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // A browser that refuses storage still gets a working, if shorter, session.
  }
}

/** The current access token, or null. Starts from whatever a previous launch stored. */
export function getStoredToken(): string | null {
  return sessionToken;
}

/** The open club, sent as `X-Club-Id`; null while no club is open (chooser, login, error). */
export function setClubId(id: number | null): void {
  clubId = id;
}

// A session can end after it opened: membership is re-checked on every request (a removed
// membership answers 403, an unusable token 401). The client only notices and reports; the
// session owner decides what the person sees. A 403 is never a lost session: it means "not
// allowed" (not a member, no permission), not "you are no longer signed in".
type SessionLostHandler = (status: 401) => void;
let onSessionLost: SessionLostHandler | null = null;

/** Register who hears that the open session is no longer usable, or pass null to stop listening. */
export function setSessionLostHandler(handler: SessionLostHandler | null): void {
  onSessionLost = handler;
}

// The endpoints that answer for their own 401s: the auth screens and the Telegram entry map
// their statuses to screens themselves, so refreshing or reporting a loss there would loop.
function refreshable(method: string, path: string): boolean {
  if (path.startsWith("/api/auth/")) return false;
  if (path === "/api/session" && method === "POST") return false;
  return true;
}

// One refresh at a time: the server rotates the refresh cookie on every call, so two parallel
// 401s must not fire two refreshes — the second would present the cookie the first just replaced.
let refreshing: Promise<string | null> | null = null;

async function attemptRefresh(): Promise<string | null> {
  refreshing ??= (async () => {
    try {
      const response = await fetch(`${window.location.origin}${REFRESH_PATH}`, {
        method: "POST",
      });
      if (!response.ok) return null;
      const data: unknown = await response.json();
      const token = (data as { token?: unknown } | null)?.token;
      return typeof token === "string" && token !== "" ? token : null;
    } catch {
      return null;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

/** The transport: sends the request, and on a 401 refreshes once and retries it. */
async function authedFetch(request: Request): Promise<Response> {
  const path = new URL(request.url).pathname;
  // Clone before the first send: a request body is a stream, and the retry needs its own copy.
  const probe = request.clone();
  const response = await fetch(request);
  if (
    response.status !== 401 ||
    sessionToken === null ||
    !refreshable(request.method, path)
  ) {
    return response;
  }
  const token = await attemptRefresh();
  if (token === null) {
    // The refresh cookie is gone or expired: nothing she does will sign her back in.
    onSessionLost?.(401);
    return response;
  }
  setSessionToken(token);
  probe.headers.set("Authorization", `Bearer ${token}`);
  return fetch(probe);
}

const client = createClient<paths>({ baseUrl: window.location.origin, fetch: authedFetch });

client.use({
  onRequest({ request }) {
    if (sessionToken) {
      request.headers.set("Authorization", `Bearer ${sessionToken}`);
    }
    if (clubId !== null) {
      request.headers.set("X-Club-Id", String(clubId));
    }
    return request;
  },
});

/** Typed GET/POST/PATCH/DELETE bound to the generated `paths`. Never hand-write request shapes. */
export const api = {
  get: client.GET,
  post: client.POST,
  patch: client.PATCH,
  del: client.DELETE,
};
