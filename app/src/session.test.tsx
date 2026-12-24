import { act, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, setClubId, setSessionLostHandler, setSessionToken } from "./api/client";
import { useT } from "./i18n";
import { L10nProvider } from "./i18n";
import { SessionProvider, useSession } from "./session";
import { SessionGate } from "./ui/Gate";

// The API client is faked wholesale: these tests are about which requests the session makes and
// what the person sees. The token store stands in for browser storage.
const store = vi.hoisted(() => ({ token: null as string | null, clubId: null as number | null }));
vi.mock("./api/client", () => ({
  api: { post: vi.fn(), get: vi.fn(), patch: vi.fn(), del: vi.fn() },
  setSessionToken: vi.fn((token: string | null) => {
    store.token = token;
  }),
  getStoredToken: vi.fn(() => store.token),
  setClubId: vi.fn((clubId: number | null) => {
    store.clubId = clubId;
  }),
  setSessionLostHandler: vi.fn(),
}));

const post = vi.mocked(api.post) as unknown as ReturnType<typeof vi.fn>;
const get = vi.mocked(api.get) as unknown as ReturnType<typeof vi.fn>;

const USER = { id: 7, first_name: "Natalia", last_name: null, username: null, photo_url: null };
const CLUB = {
  id: 1,
  title: "Gossip Club",
  locale: "en",
  timezone: "UTC",
  owner_id: 7,
  tg_chat_id: null,
};
// POST /api/session (Telegram) and GET /api/session (browser restore) both answer this.
const OPENED = { user: USER, clubs: [], token: "jwt.value" };
const SESSION = {
  user: USER,
  club: CLUB,
  clubs: [CLUB],
  role: "owner",
  permissions: ["club.settings.read", "club.members.manage"],
  locale: "en",
  timezone: "UTC",
};

function answer(status: number, data?: unknown) {
  return { data, response: { status } };
}

function Probe() {
  const session = useSession();
  const t = useT();
  const role = session.status === "ready" ? session.role : "nobody";
  const permissions = session.status === "ready" ? session.permissions.length : 0;
  return (
    <>
      <p>
        {session.status}:{session.user?.first_name ?? "nobody"}:
        {session.club?.title ?? "no club"}:{role}:{permissions}
      </p>
      <p data-testid="word">{t("more-title")}</p>
      <p data-testid="zone">{session.status === "ready" ? session.timezone : "no zone yet"}</p>
      <p data-testid="locale">{session.locale}</p>
      <p data-testid="names">
        {session.user ? `${session.user.first_name}|${session.user.last_name ?? ""}` : "nobody"}
      </p>
    </>
  );
}

function Actions() {
  const session = useSession();
  if (session.status !== "ready") return null;
  const second = { ...CLUB, id: 2, title: "Second Club" };
  return (
    <>
      <button type="button" onClick={() => void session.switchClub(second.id)}>
        switch
      </button>
      <button type="button" onClick={() => session.openChooser()}>
        chooser
      </button>
      <button
        type="button"
        onClick={() =>
          session.applySettings({
            locale: "ua",
            timezone: "Europe/Berlin",
            first_name: "Nat",
            last_name: "Kovalenko",
          })
        }
      >
        apply
      </button>
      <button type="button" onClick={() => void session.logout()}>
        logout
      </button>
      <button type="button" onClick={() => void session.refreshClubSession()}>
        refresh
      </button>
    </>
  );
}

// Stands in for the login screen: hands an opened session to the provider, the way a successful
// browser sign-in does.
function FakeSignIn() {
  const session = useSession();
  if (session.status !== "auth") return null;
  return (
    <button type="button" onClick={() => session.signedIn({ ...OPENED, clubs: [CLUB] })}>
      fake-signin
    </button>
  );
}

function renderGate(strict = false, withActions = false) {
  // FakeSignIn sits beside the gate, not inside it: the gate replaces its children with the
  // login screens while the session is in the auth state.
  const tree = (
    <SessionProvider>
      <L10nProvider locale="en">
        <FakeSignIn />
        <SessionGate>
          <Probe />
          {withActions ? <Actions /> : null}
        </SessionGate>
      </L10nProvider>
    </SessionProvider>
  );
  return render(strict ? <StrictMode>{tree}</StrictMode> : tree);
}

function telegram(initData: string, startParam = "") {
  window.Telegram = {
    WebApp: {
      initData,
      initDataUnsafe: startParam ? { start_param: startParam } : {},
      expand: vi.fn(),
      setHeaderColor: vi.fn(),
      setBackgroundColor: vi.fn(),
      setBottomBarColor: vi.fn(),
    },
  };
}

function browser() {
  delete window.Telegram;
}

beforeEach(() => {
  post.mockReset();
  get.mockReset();
  store.token = null;
  store.clubId = null;
  window.history.replaceState(null, "", "/");
});

afterEach(() => {
  vi.clearAllMocks();
  delete window.Telegram;
});

// ---------------------------------------------------------------- inside Telegram

it("posts initData once on mount, shows the chooser and stores the token", async () => {
  telegram("signed-init-data");
  post.mockResolvedValue(answer(200, { ...OPENED, clubs: [CLUB] }));
  renderGate(true); // StrictMode double-runs effects; still one request

  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith("/api/session", { body: { init_data: "signed-init-data" } });
  expect(setSessionToken).toHaveBeenCalledWith("jwt.value");
  expect(store.token).toBe("jwt.value");
  expect(store.clubId).toBeNull(); // no club is open on the chooser
  expect(screen.getByRole("button", { name: /Create a club/ })).toBeInTheDocument();
});

it("lists the caller's clubs and opens one with the user JWT, not a new initData post", async () => {
  telegram("signed-init-data");
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, { ...OPENED, clubs: [CLUB] }) : answer(200, SESSION),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));

  expect(await screen.findByText("ready:Natalia:Gossip Club:owner:2")).toBeInTheDocument();
  expect(post).toHaveBeenLastCalledWith("/api/session/club", { body: { club_id: 1 } });
  expect(store.clubId).toBe(1);
});

it("creates a club without init_data and opens the new session on it", async () => {
  telegram("signed-init-data");
  const created = {
    ...SESSION,
    club: { ...CLUB, id: 2, title: "Новий клуб", locale: "ua" },
    locale: "ua",
  };
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, OPENED) : answer(201, created),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Create a club/ }));
  expect(screen.getByRole("heading", { name: "New club" })).toBeInTheDocument();

  fireEvent.change(screen.getByLabelText(/Club name/), { target: { value: "  Новий клуб  " } });
  fireEvent.click(screen.getByRole("radio", { name: "Українська" }));
  fireEvent.change(screen.getByLabelText(/Time zone/), { target: { value: "Europe/Kyiv" } });
  fireEvent.click(screen.getByRole("button", { name: "Create club" }));

  expect(await screen.findByText("ready:Natalia:Новий клуб:owner:2")).toBeInTheDocument();
  expect(post).toHaveBeenLastCalledWith("/api/clubs", {
    body: { title: "Новий клуб", locale: "ua", timezone: "Europe/Kyiv" },
  });
  expect(store.clubId).toBe(2);
});

it("says why creating a club was refused, and stays on the form", async () => {
  telegram("signed-init-data");
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, OPENED) : answer(403),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Create a club/ }));
  fireEvent.change(screen.getByLabelText(/Club name/), { target: { value: "Club" } });
  fireEvent.click(screen.getByRole("button", { name: "Create club" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("You cannot create clubs.");
  expect(screen.getByRole("heading", { name: "New club" })).toBeInTheDocument();
});

it("joins by a join_ deep link and opens the joined club without showing the chooser", async () => {
  telegram("signed-init-data", "join_invite-code");
  post.mockImplementation(async (path: string) => {
    if (path === "/api/session") return answer(200, OPENED);
    if (path === "/api/clubs/join") return answer(200, { club: CLUB });
    return answer(200, SESSION);
  });
  renderGate();

  expect(await screen.findByText("ready:Natalia:Gossip Club:owner:2")).toBeInTheDocument();
  expect(post.mock.calls.map(([path]) => path)).toEqual([
    "/api/session",
    "/api/clubs/join",
    "/api/session/club",
  ]);
  expect(post).toHaveBeenCalledWith("/api/clubs/join", {
    body: { code: "invite-code" },
  });
});

it("shows the chooser with a clear message when the join_ code is not recognised", async () => {
  telegram("signed-init-data", "join_stale-code");
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, OPENED) : answer(404),
  );
  renderGate();

  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(
    "That invite link is not valid or has expired.",
  );
  expect(post.mock.calls.map(([path]) => path)).toEqual(["/api/session", "/api/clubs/join"]);
  expect(store.clubId).toBeNull();
});

it("completes a link_ deep link from the profile and opens its chooser", async () => {
  telegram("signed-init-data", "link_one-time-token");
  post.mockResolvedValue(answer(200, { ...OPENED, clubs: [CLUB] }));
  renderGate();

  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith("/api/auth/link-telegram", {
    body: { init_data: "signed-init-data", token: "one-time-token" },
  });
  expect(setSessionToken).toHaveBeenCalledWith("jwt.value");
});

it("explains a refused link_ deep link instead of looping", async () => {
  telegram("signed-init-data", "link_used-up");
  post.mockResolvedValue(answer(400));
  renderGate();
  expect(
    await screen.findByRole("heading", { name: /This Telegram link did not work/ }),
  ).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

it.each([
  [401, /We could not confirm who you are/],
  [403, /Something went wrong/],
  [500, /Something went wrong/],
])("Telegram entry status %i shows its own explanation", async (status, title) => {
  telegram("signed-init-data");
  post.mockResolvedValue(answer(status));
  renderGate();
  expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
});

it("shows a retry affordance when the entry call fails, and retrying recovers", async () => {
  telegram("signed-init-data");
  post.mockRejectedValueOnce(new TypeError("network down"));
  post.mockResolvedValueOnce(answer(200, OPENED));
  renderGate();

  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));

  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(2);
});

it("still opens the app when a chrome call throws, as on a client older than Bot API 6.9", async () => {
  telegram("signed-init-data");
  post.mockResolvedValue(answer(200, OPENED));
  window.Telegram!.WebApp!.setHeaderColor = () => {
    throw new Error("WebAppHeaderColorKeyInvalid");
};
  renderGate();
  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(1);
});

it("does not try to join when the start parameter is not an invite", async () => {
  telegram("signed-init-data", "reading_9");
  post.mockResolvedValue(answer(200, OPENED));
  renderGate();
  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(post.mock.calls.map(([path]) => path)).toEqual(["/api/session"]);
});

// ---------------------------------------------------------------- in an ordinary browser

it("shows the sign-in screens when the browser has no token, without posting anything", async () => {
  browser();
  renderGate();
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
  expect(get).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: /No account yet\? Create one/ })).toBeInTheDocument();
});

it("restores a stored token through GET /api/session and keeps the fresh one", async () => {
  browser();
  store.token = "old.jwt";
  get.mockResolvedValue(answer(200, { ...OPENED, clubs: [CLUB] }));
  renderGate();

  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(get).toHaveBeenCalledWith("/api/session");
  expect(setSessionToken).toHaveBeenLastCalledWith("jwt.value");
  expect(store.token).toBe("jwt.value");
});

it("opens an email link even when a stored session exists, without restoring it", async () => {
  browser();
  store.token = "old.jwt";
  window.history.replaceState(null, "", "/?verify_email=one-time-raw");
  post.mockResolvedValue(answer(200, { message: "email verified" }));
  renderGate();

  expect(await screen.findByRole("heading", { name: "Email confirmed. You can sign in now." })).toBeInTheDocument();
  expect(get).not.toHaveBeenCalled();
  expect(post).toHaveBeenCalledWith("/api/auth/verify-email", { body: { token: "one-time-raw" } });
  expect(window.location.search).toBe("");
});

it("moves to the sign-in screens when the stored token is dead, and forgets it", async () => {
  browser();
  store.token = "dead.jwt";
  get.mockResolvedValue(answer(401));
  renderGate();

  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(store.token).toBeNull();
});

it("says so when the restore call fails for a reason other than a dead token", async () => {
  browser();
  store.token = "old.jwt";
  get.mockResolvedValue(answer(500));
  renderGate();
  expect(await screen.findByRole("heading", { name: /Something went wrong/ })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(get).toHaveBeenCalledTimes(2);
});

it("joins a ?join= invite link after restoring the session", async () => {
  browser();
  store.token = "old.jwt";
  window.history.replaceState(null, "", "/?join=web-code");
  get.mockResolvedValue(answer(200, { ...OPENED, clubs: [] }));
  post.mockImplementation(async (path: string) => {
    if (path === "/api/clubs/join") return answer(200, { club: CLUB });
    return answer(200, SESSION);
  });
  renderGate();

  expect(await screen.findByText("ready:Natalia:Gossip Club:owner:2")).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith("/api/clubs/join", { body: { code: "web-code" } });
  expect(window.location.search).toBe(""); // the parameter is spent, a reload will not repeat it
});

it("shows the chooser with a message when the ?join= code is not recognised", async () => {
  browser();
  store.token = "old.jwt";
  window.history.replaceState(null, "", "/?join=stale");
  get.mockResolvedValue(answer(200, OPENED));
  post.mockResolvedValue(answer(404));
  renderGate();

  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(
    "That invite link is not valid or has expired.",
  );
});

it("keeps a ?join= invite link until the person signs in, then honours it", async () => {
  browser();
  window.history.replaceState(null, "", "/?join=web-code");
  post.mockImplementation(async (path: string) => {
    if (path === "/api/clubs/join") return answer(200, { club: CLUB });
    return answer(200, SESSION);
  });
  renderGate();
  await screen.findByRole("heading", { name: "Sign in" });
  expect(post).not.toHaveBeenCalled(); // nothing happens before there is an account

  fireEvent.click(screen.getByRole("button", { name: "fake-signin" }));
  expect(await screen.findByText("ready:Natalia:Gossip Club:owner:2")).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith("/api/clubs/join", { body: { code: "web-code" } });
});

it("signs out: revokes the refresh session, forgets the token and shows the login screens", async () => {
  browser();
  store.token = "old.jwt";
  get.mockResolvedValue(answer(200, { ...OPENED, clubs: [CLUB] }));
  post.mockImplementation(async (path: string) =>
    path === "/api/session/club" ? answer(200, SESSION) : answer(204),
  );
  renderGate(false, true);
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:owner:2");

  fireEvent.click(screen.getByRole("button", { name: "logout" }));
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith("/api/auth/logout");
  expect(store.token).toBeNull();
  expect(store.clubId).toBeNull();
});

it("switches clubs with the user JWT and opens the new club's session", async () => {
  browser();
  store.token = "old.jwt";
  const second = { ...CLUB, id: 2, title: "Second Club", locale: "ua" };
  get.mockResolvedValue(answer(200, { ...OPENED, clubs: [CLUB, second] }));
  post.mockImplementation(async (path: string, options?: { body?: { club_id?: number } }) => {
    if (options?.body?.club_id === 2) {
      return answer(200, { ...SESSION, club: second, clubs: [CLUB, second], locale: "ua" });
    }
    return answer(200, { ...SESSION, clubs: [CLUB, second] });
  });
  renderGate(false, true);
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:owner:2");
  fireEvent.click(screen.getByRole("button", { name: "switch" }));
  expect(await screen.findByText("ready:Natalia:Second Club:owner:2")).toBeInTheDocument();
  expect(post).toHaveBeenLastCalledWith("/api/session/club", { body: { club_id: 2 } });
  expect(store.clubId).toBe(2);
});

it("goes back to the chooser with the known clubs, keeping the user token", async () => {
  browser();
  store.token = "old.jwt";
  const second = { ...CLUB, id: 2, title: "Second Club" };
  get.mockResolvedValue(answer(200, { ...OPENED, clubs: [CLUB, second] }));
  post.mockResolvedValue(answer(200, { ...SESSION, clubs: [CLUB, second] }));
  renderGate(false, true);
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:owner:2");
  fireEvent.click(screen.getByRole("button", { name: "chooser" }));
  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Second Club/ })).toBeInTheDocument();
  expect(store.token).toBe("jwt.value"); // the user JWT outlives the club
  expect(store.clubId).toBeNull();
});

it("applies the saved profile settings to the session without another request", async () => {
  browser();
  store.token = "old.jwt";
  get.mockResolvedValue(answer(200, { ...OPENED, clubs: [CLUB] }));
  post.mockResolvedValue(answer(200, SESSION));
  renderGate(false, true);
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:owner:2");
  fireEvent.click(screen.getByRole("button", { name: "apply" }));
  expect(await screen.findByText("ua")).toBeInTheDocument();
  expect(screen.getByTestId("names")).toHaveTextContent("Nat|Kovalenko");
  // The restore is a GET and entering the club a POST; applying settings asks nothing.
  expect(get).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledTimes(1);
});

it("refreshes the club session when the role changed under it", async () => {
  browser();
  store.token = "old.jwt";
  get.mockResolvedValue(answer(200, { ...OPENED, clubs: [CLUB] }));
  post.mockResolvedValue(answer(200, SESSION));
  renderGate(false, true);
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:owner:2");
  post.mockResolvedValue(
    answer(200, { ...SESSION, role: "moderator", permissions: ["club.settings.read"] }),
  );
  fireEvent.click(screen.getByRole("button", { name: "refresh" }));
  expect(await screen.findByText("ready:Natalia:Gossip Club:moderator:1")).toBeInTheDocument();
});

// The token lasts seven days and membership is re-checked on every request, so a session can end
// after it opened. The client reports it; the gate must then say why, not leave her on a screen
// whose every save fails with "check your connection".
function lostHandler(): (status: 401) => void {
  const calls = vi.mocked(setSessionLostHandler).mock.calls.filter(([handler]) => handler !== null);
  return calls[calls.length - 1][0]!;
}

async function openBrowserSession() {
  browser();
  store.token = "old.jwt";
  get.mockResolvedValue(answer(200, { ...OPENED, clubs: [CLUB] }));
  post.mockResolvedValue(answer(200, SESSION));
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:owner:2");
}

it("moves a browser to the login screens when the session is lost, and drops the token", async () => {
  await openBrowserSession();
  act(() => lostHandler()(401));
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(store.token).toBeNull();
});

it("shows the could-not-confirm screen inside Telegram when the session is lost", async () => {
  telegram("signed-init-data");
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, { ...OPENED, clubs: [CLUB] }) : answer(200, SESSION),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:owner:2");
  act(() => lostHandler()(401));
  expect(
    await screen.findByRole("heading", { name: /We could not confirm who you are/ }),
  ).toBeInTheDocument();
  expect(store.token).toBeNull();
});

it("ignores a loss reported before the session opened", async () => {
  browser();
  store.token = "old.jwt";
  get.mockImplementation(() => new Promise(() => {})); // never answers
  renderGate();
  expect(screen.getByText("Loading…")).toBeInTheDocument();
  act(() => lostHandler()(401));
  expect(screen.getByText("Loading…")).toBeInTheDocument();
});
