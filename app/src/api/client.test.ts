import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, setSessionLostHandler, setSessionToken } from "./client";

function stubFetch() {
  const fetchMock = vi.fn(async (_request: Request) => new Response("{}", { status: 200 }));
  return fetchMock;
}

async function sentAuthorization(fetchMock: ReturnType<typeof stubFetch>) {
  await api.get("/health", { fetch: fetchMock });
  const request = fetchMock.mock.calls[0][0];
  return request.headers.get("Authorization");
}

afterEach(() => {
  setSessionToken(null);
});

it("sends no Authorization header when no token is set", async () => {
  expect(await sentAuthorization(stubFetch())).toBeNull();
});

it("sends a Bearer token once one is set, and stops after it is cleared", async () => {
  setSessionToken("abc.def");
  expect(await sentAuthorization(stubFetch())).toBe("Bearer abc.def");

  setSessionToken(null);
  expect(await sentAuthorization(stubFetch())).toBeNull();
});

// A session that dies after it opened: the token lasts six hours, membership is re-checked
// on every request. The client reports it once; whoever owns the session decides what to show.
function answering(status: number) {
  return vi.fn(async (_request: Request) => new Response("{}", { status }));
}

describe("a session that is lost after it opened", () => {
  const lost = vi.fn();
  beforeEach(() => {
    lost.mockReset();
    setSessionLostHandler(lost);
    setSessionToken("abc.def");
  });
  afterEach(() => {
    setSessionLostHandler(null);
  });

  it("reports a 401 at once: the token is unusable, and nothing she does will change that", async () => {
    await api.get("/api/home", { fetch: answering(401) });
    expect(lost).toHaveBeenCalledExactlyOnceWith(401);
  });

  it("does not report a single 403: Telegram being unreachable also answers 403 for a working member", async () => {
    await api.get("/api/home", { fetch: answering(403) });
    expect(lost).not.toHaveBeenCalled();
  });

  it("reports a second 403 in a row", async () => {
    await api.get("/api/home", { fetch: answering(403) });
    await api.get("/api/home", { fetch: answering(403) });
    expect(lost).toHaveBeenCalledExactlyOnceWith(403);
  });

  it("forgets a lone 403 once anything succeeds", async () => {
    await api.get("/api/home", { fetch: answering(403) });
    await api.get("/api/home", { fetch: answering(200) });
    await api.get("/api/home", { fetch: answering(403) });
    expect(lost).not.toHaveBeenCalled();
  });

  it("never reports a 403 from an admin endpoint: that can mean only 'not an admin'", async () => {
    for (let i = 0; i < 3; i++) await api.post("/api/admin/readings", { body: {} as never, fetch: answering(403) });
    expect(lost).not.toHaveBeenCalled();
  });

  it("never reports the answer to the session-opening request itself", async () => {
    await api.post("/api/session", { body: { init_data: "x" }, fetch: answering(401) });
    await api.post("/api/session", { body: { init_data: "x" }, fetch: answering(403) });
    await api.post("/api/session", { body: { init_data: "x" }, fetch: answering(403) });
    expect(lost).not.toHaveBeenCalled();
  });

  it("reports nothing when there is no session to lose", async () => {
    setSessionToken(null);
    await api.get("/api/home", { fetch: answering(401) });
    expect(lost).not.toHaveBeenCalled();
  });

  it("still hands the response to the caller", async () => {
    const { response } = await api.get("/api/home", { fetch: answering(401) });
    expect(response.status).toBe(401);
  });
});
