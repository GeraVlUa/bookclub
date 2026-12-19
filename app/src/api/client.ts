import createClient from "openapi-fetch";
import type { paths } from "./types";

// A plain typed transport. The session JWT is issued by POST /api/session (from initData, sent
// once per app entry); whoever obtains it hands it over with setSessionToken.
let sessionToken: string | null = null;

/** Set the session JWT, or pass null to clear it. */
export function setSessionToken(token: string | null): void {
  sessionToken = token;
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

/** Typed GET/POST bound to the generated `paths`. Never hand-write request shapes. */
export const api = {
  get: client.GET,
  post: client.POST,
};
