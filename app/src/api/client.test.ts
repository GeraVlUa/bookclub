import { afterEach, expect, it, vi } from "vitest";
import { api, setSessionToken } from "./client";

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
