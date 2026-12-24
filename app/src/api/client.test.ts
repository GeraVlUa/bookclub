import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, getStoredToken, setClubId, setSessionLostHandler, setSessionToken } from "./client";

const TOKEN_KEY = "bookclub.token";
const REFRESH_URL = `${window.location.origin}/api/auth/refresh`;

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** The fetch the client actually calls: every test decides what the network answers. */
function stubFetch(answers: Array<Response | (() => Response)>) {
  const calls: Array<Request | string> = [];
  const fetchMock = vi.fn(async (input: Request | string) => {
    calls.push(input);
    const answer = answers.shift();
    if (!answer) throw new Error(`unexpected extra fetch: ${String(input)}`);
    return typeof answer === "function" ? answer() : answer;
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, calls };
}

function requestOf(call: Request | string): Request {
  return typeof call === "string" ? new Request(call) : call;
}

beforeEach(() => {
  window.localStorage.clear();
  setSessionToken(null);
  setClubId(null);
  setSessionLostHandler(null);
  vi.unstubAllGlobals();
});

afterEach(() => {
  vi.unstubAllGlobals();
  setSessionToken(null);
  setClubId(null);
  setSessionLostHandler(null);
});

describe("the token", () => {
  it("sends no Authorization header when no token is set", async () => {
    const { calls } = stubFetch([jsonResponse({}, 200)]);
    await api.get("/health");
    expect(requestOf(calls[0]).headers.get("Authorization")).toBeNull();
  });

  it("sends a Bearer token once one is set, and stops after it is cleared", async () => {
    const { calls } = stubFetch([jsonResponse({}), jsonResponse({})]);
    setSessionToken("abc.def");
    await api.get("/health");
    expect(requestOf(calls[0]).headers.get("Authorization")).toBe("Bearer abc.def");

    setSessionToken(null);
    await api.get("/health");
    expect(requestOf(calls[1]).headers.get("Authorization")).toBeNull();
  });

  it("keeps the token in browser storage, and clears it on sign-out", async () => {
    setSessionToken("abc.def");
    expect(window.localStorage.getItem(TOKEN_KEY)).toBe("abc.def");
    setSessionToken(null);
    expect(window.localStorage.getItem(TOKEN_KEY)).toBeNull();
  });

  it("starts from whatever a previous launch stored", async () => {
    window.localStorage.setItem(TOKEN_KEY, "stored.jwt");
    vi.resetModules();
    const fresh = await import("./client");
    expect(fresh.getStoredToken()).toBe("stored.jwt");
  });
});

describe("the club context", () => {
  it("sends X-Club-Id while a club is open, and nothing when it is not", async () => {
    const { calls } = stubFetch([jsonResponse({}), jsonResponse({})]);
    setClubId(3);
    await api.get("/health");
    expect(requestOf(calls[0]).headers.get("X-Club-Id")).toBe("3");

    setClubId(null);
    await api.get("/health");
    expect(requestOf(calls[1]).headers.get("X-Club-Id")).toBeNull();
  });
});

// A session that dies after it opened: the access token lasts seven days, and membership behind
// it is re-checked on every request. A 401 first means "try the refresh cookie"; only when that
// fails is the session lost. The auth endpoints and the Telegram entry answer for themselves.
describe("a 401 on an ordinary request", () => {
  const lost = vi.fn();
  beforeEach(() => {
    lost.mockReset();
    setSessionLostHandler(lost);
    setSessionToken("old.jwt");
  });

  it("refreshes once and retries the request with the new token", async () => {
    const { calls } = stubFetch([
      jsonResponse({}, 401), // the original request
      jsonResponse({ token: "new.jwt" }), // the refresh
      jsonResponse({ readings: [] }), // the retry
    ]);
    const { response } = await api.get("/api/home");

    expect(response.status).toBe(200);
    expect(calls).toHaveLength(3);
    expect(calls[1]).toBe(REFRESH_URL);
    expect(requestOf(calls[2]).headers.get("Authorization")).toBe("Bearer new.jwt");
    expect(getStoredToken()).toBe("new.jwt");
    expect(window.localStorage.getItem(TOKEN_KEY)).toBe("new.jwt");
    expect(lost).not.toHaveBeenCalled();
  });

  it("reports the session lost, and still hands the 401 to the caller, when refresh fails", async () => {
    const { calls } = stubFetch([jsonResponse({}, 401), jsonResponse({}, 401)]);
    const { response } = await api.get("/api/home");

    expect(response.status).toBe(401);
    expect(calls).toHaveLength(2);
    expect(lost).toHaveBeenCalledExactlyOnceWith(401);
  });

  it("never refreshes on the auth endpoints or the Telegram entry: they answer for themselves", async () => {
    const { calls } = stubFetch([
      jsonResponse({}, 401), // POST /api/auth/logout
      jsonResponse({}, 401), // GET /api/auth/me
      jsonResponse({}, 401), // POST /api/session
    ]);
    await api.post("/api/auth/logout");
    await api.get("/api/auth/me");
    await api.post("/api/session", { body: { init_data: "x" } });

    expect(calls).toHaveLength(3); // three requests, no refresh in between
    expect(lost).not.toHaveBeenCalled();
  });

  it("refreshes only once when several requests fail at the same moment", async () => {
    // The server rotates the refresh cookie on every call, so two parallel refreshes would
    // present the cookie the first one just replaced and log the person out.
    const fetchMock = vi.fn(async (input: Request | string) => {
      const url = typeof input === "string" ? input : input.url;
      if (url === REFRESH_URL) return jsonResponse({ token: "new.jwt" });
      return jsonResponse({}, 401);
    });
    vi.stubGlobal("fetch", fetchMock);

    await Promise.all([api.get("/api/home"), api.get("/api/books")]);
    const refreshCalls = fetchMock.mock.calls.filter(
      ([input]) => (typeof input === "string" ? input : input.url) === REFRESH_URL,
    );
    expect(refreshCalls).toHaveLength(1);
  });

  it("does nothing when there is no token to refresh", async () => {
    setSessionToken(null);
    const { calls } = stubFetch([jsonResponse({}, 401)]);
    await api.get("/api/home");
    expect(calls).toHaveLength(1);
    expect(lost).not.toHaveBeenCalled();
  });

  it("never reports a 403: it means 'not allowed', not 'you are no longer signed in'", async () => {
    const { calls } = stubFetch([jsonResponse({}, 403), jsonResponse({}, 403)]);
    await api.get("/api/home");
    await api.post("/api/admin/readings", { body: {} as never });
    expect(calls).toHaveLength(2);
    expect(lost).not.toHaveBeenCalled();
  });
});
