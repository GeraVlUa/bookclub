import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, setSessionLostHandler, setSessionToken } from "./api/client";
import { L10nProvider, useT } from "./i18n";
import { SessionProvider, useSession } from "./session";
import { SessionGate } from "./ui/Gate";

vi.mock("./api/client", () => ({
  api: { post: vi.fn(), get: vi.fn(), patch: vi.fn() },
  setSessionToken: vi.fn(),
  setSessionLostHandler: vi.fn(),
}));

const post = vi.mocked(api.post) as unknown as ReturnType<typeof vi.fn>;

const USER = { id: 7, first_name: "Natalia", display_name: "Natalia", username: null, photo_url: null };
const CLUB = { id: 1, title: "Gossip Club", locale: "en", timezone: "UTC", tg_chat_id: null };
const CHOOSER = { user: USER, clubs: [], can_create: true };
const SESSION = {
  user: USER,
  club: CLUB,
  clubs: [CLUB],
  can_create: true,
  is_admin: true,
  locale: "en",
  timezone: "UTC",
  token: "jwt.value",
};

function answer(status: number, data?: unknown) {
  return { data, response: { status } };
}

function Probe() {
  const { status, user, club, isAdmin, timezone, locale } = useSession();
  const t = useT();
  return (
    <>
      <p>
        {status}:{user?.first_name ?? "nobody"}:{club?.title ?? "no club"}:{isAdmin ? "admin" : "plain"}
      </p>
      <p data-testid="word">{t("more-title")}</p>
      <p data-testid="zone">{timezone ?? "no zone yet"}</p>
      <p data-testid="locale">{locale}</p>
      <p data-testid="display-name">{user?.display_name ?? "nobody"}</p>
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
          session.applySettings({ locale: "uk", timezone: "Europe/Berlin", display_name: "Nat" })
        }
      >
        apply
      </button>
    </>
  );
}

function renderGate(strict = false) {
  const tree = (
    <SessionProvider>
      <Locale />
    </SessionProvider>
  );
  return render(strict ? <StrictMode>{tree}</StrictMode> : tree);
}

// The same wiring as main.tsx: the locale comes from the session.
function Locale() {
  const { locale } = useSession();
  return (
    <L10nProvider locale={locale}>
      <SessionGate>
        <Probe />
      </SessionGate>
    </L10nProvider>
  );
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

beforeEach(() => {
  telegram("signed-init-data");
  post.mockReset();
});

afterEach(() => {
  vi.clearAllMocks();
  delete window.Telegram;
});

it("posts initData once on mount, shows the chooser and sets no token yet", async () => {
  post.mockResolvedValue(answer(200, CHOOSER));
  renderGate(true); // StrictMode double-runs effects; still one request

  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith("/api/session", { body: { init_data: "signed-init-data" } });
  expect(setSessionToken).not.toHaveBeenCalledWith(expect.any(String));
  expect(screen.getByRole("button", { name: /Create a club/ })).toBeInTheDocument();
});

it("lists the caller's clubs and opens one with a club-scoped session", async () => {
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, { ...CHOOSER, clubs: [CLUB] }) : answer(200, SESSION),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));

  expect(await screen.findByText("ready:Natalia:Gossip Club:admin")).toBeInTheDocument();
  expect(post).toHaveBeenLastCalledWith("/api/session/club", {
    body: { init_data: "signed-init-data", club_id: 1 },
  });
  expect(setSessionToken).toHaveBeenCalledWith("jwt.value");
});

it("does not store the token anywhere in the browser", async () => {
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, { ...CHOOSER, clubs: [CLUB] }) : answer(200, SESSION),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:admin");
  expect(JSON.stringify({ ...localStorage })).not.toContain("jwt.value");
  expect(JSON.stringify({ ...sessionStorage })).not.toContain("jwt.value");
});

it("exposes the club's timezone and the server's locale from the session", async () => {
  const ukSession = { ...SESSION, locale: "uk", timezone: "Europe/Kyiv" };
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, { ...CHOOSER, clubs: [CLUB] }) : answer(200, ukSession),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:admin");
  expect(screen.getByTestId("zone")).toHaveTextContent("Europe/Kyiv");
  expect(screen.getByTestId("locale")).toHaveTextContent("uk");
  expect(screen.getByTestId("word")).toHaveTextContent("Ще");
});

it("hides the create button when the user may not create clubs", async () => {
  post.mockResolvedValue(answer(200, { ...CHOOSER, can_create: false }));
  renderGate();
  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Create a club/ })).not.toBeInTheDocument();
  expect(screen.getByText(/Open an invite link from a club admin to join a club\./)).toBeInTheDocument();
});

it("creates a club from the chooser and opens the new session on it", async () => {
  const created = {
    ...SESSION,
    club: { ...CLUB, id: 2, title: "Новий клуб", locale: "uk" },
    locale: "uk",
    token: "created.jwt",
  };
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, CHOOSER) : answer(201, created),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Create a club/ }));
  expect(screen.getByRole("heading", { name: "New club" })).toBeInTheDocument();

  fireEvent.change(screen.getByLabelText(/Club name/), { target: { value: "  Новий клуб  " } });
  fireEvent.click(screen.getByRole("radio", { name: "Українська" }));
  fireEvent.change(screen.getByLabelText(/Time zone/), { target: { value: "Europe/Kyiv" } });
  fireEvent.click(screen.getByRole("button", { name: "Create club" }));

  expect(await screen.findByText("ready:Natalia:Новий клуб:admin")).toBeInTheDocument();
  expect(post).toHaveBeenLastCalledWith("/api/clubs", {
    body: {
      init_data: "signed-init-data",
      title: "Новий клуб",
      locale: "uk",
      timezone: "Europe/Kyiv",
    },
  });
  expect(setSessionToken).toHaveBeenCalledWith("created.jwt");
});

it("says why creating a club was refused, and stays on the form", async () => {
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, CHOOSER) : answer(403),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Create a club/ }));
  fireEvent.change(screen.getByLabelText(/Club name/), { target: { value: "Club" } });
  fireEvent.click(screen.getByRole("button", { name: "Create club" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("You cannot create clubs.");
  expect(screen.getByRole("heading", { name: "New club" })).toBeInTheDocument();
  expect(setSessionToken).not.toHaveBeenCalledWith(expect.any(String));
});

it("reports an invalid club form from the server", async () => {
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, CHOOSER) : answer(422),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Create a club/ }));
  fireEvent.change(screen.getByLabelText(/Club name/), { target: { value: "Club" } });
  fireEvent.click(screen.getByRole("button", { name: "Create club" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Check the name and time zone and try again.",
  );
});

it("joins by invite link and opens the joined club without showing the chooser", async () => {
  telegram("signed-init-data", "join_invite-code");
  post.mockImplementation(async (path: string) => {
    if (path === "/api/session") return answer(200, { ...CHOOSER, can_create: false });
    if (path === "/api/clubs/join") return answer(200, { club: CLUB });
    return answer(200, SESSION);
  });
  renderGate();

  expect(await screen.findByText("ready:Natalia:Gossip Club:admin")).toBeInTheDocument();
  expect(post.mock.calls.map(([path]) => path)).toEqual([
    "/api/session",
    "/api/clubs/join",
    "/api/session/club",
  ]);
  expect(post).toHaveBeenCalledWith("/api/clubs/join", {
    body: { init_data: "signed-init-data", code: "invite-code" },
  });
  expect(post).toHaveBeenCalledWith("/api/session/club", {
    body: { init_data: "signed-init-data", club_id: 1 },
  });
  expect(setSessionToken).toHaveBeenCalledWith("jwt.value");
});

it("shows the chooser with a clear message when the invite code is not recognised", async () => {
  telegram("signed-init-data", "join_stale-code");
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, { ...CHOOSER, can_create: false }) : answer(404),
  );
  renderGate();

  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(
    "That invite link is not valid or has expired.",
  );
  expect(post.mock.calls.map(([path]) => path)).toEqual(["/api/session", "/api/clubs/join"]);
  expect(setSessionToken).not.toHaveBeenCalledWith(expect.any(String));
});

it("does not try to join when the start parameter is not an invite", async () => {
  telegram("signed-init-data", "reading_9");
  post.mockResolvedValue(answer(200, CHOOSER));
  renderGate();
  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(post.mock.calls.map(([path]) => path)).toEqual(["/api/session"]);
});

it.each([
  [401, /We could not confirm who you are/],
  [403, /Something went wrong/],
  [500, /Something went wrong/],
])("status %i shows its own explanation", async (status, title) => {
  post.mockResolvedValue(answer(status));
  renderGate();
  expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
  expect(setSessionToken).not.toHaveBeenCalledWith(expect.any(String));
});

it("shows a retry affordance when the call fails, and retrying recovers", async () => {
  post.mockRejectedValueOnce(new TypeError("network down"));
  post.mockResolvedValueOnce(answer(200, CHOOSER));
  renderGate();

  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));

  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(2);
});

it("offers no retry when initData is invalid or the page was not opened from Telegram", async () => {
  post.mockResolvedValue(answer(401));
  const { unmount } = renderGate();
  await screen.findByRole("heading", { name: /confirm who you are/ });
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  unmount();

  telegram("");
  renderGate();
  await screen.findByRole("heading", { name: /Open this from Telegram/ });
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

it("falls into the generic failure outside Telegram instead of crashing", async () => {
  delete window.Telegram;
  renderGate();
  await waitFor(() =>
    expect(screen.getByRole("heading", { name: /Something went wrong/ })).toBeInTheDocument(),
  );
  expect(post).not.toHaveBeenCalled();
});

it("tells the person to open it from Telegram when initData is empty, without posting", async () => {
  telegram("");
  renderGate();
  expect(await screen.findByRole("heading", { name: /Open this from Telegram/ })).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
});

it("still opens the app when a chrome call throws, as on a client older than Bot API 6.9", async () => {
  post.mockResolvedValue(answer(200, CHOOSER));
  window.Telegram!.WebApp!.setHeaderColor = () => {
    throw new Error("WebAppHeaderColorKeyInvalid");
  };
  renderGate();
  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(1);
});

it("still opens the app when expand throws", async () => {
  post.mockResolvedValue(answer(200, CHOOSER));
  window.Telegram!.WebApp!.expand = () => {
    throw new Error("boom");
  };
  renderGate();
  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
});

// The token lives six hours and the membership behind it is re-checked on every request, so a
// session can end after it opened. The client reports it; the gate must then say why, not leave
// her on a screen whose every save fails with "check your connection".
function lostHandler(): (status: 401) => void {
  const calls = vi.mocked(setSessionLostHandler).mock.calls.filter(([handler]) => handler !== null);
  return calls[calls.length - 1][0]!;
}

async function openSession() {
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, { ...CHOOSER, clubs: [CLUB] }) : answer(200, SESSION),
  );
  renderGate();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:admin");
}

it("shows the could-not-confirm screen when the session is lost to a 401, and drops the token", async () => {
  await openSession();
  act(() => lostHandler()(401));
  expect(await screen.findByRole("heading", { name: /We could not confirm who you are/ })).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument(); // opening again cannot fix it
  expect(setSessionToken).toHaveBeenLastCalledWith(null);
});

it("does not post initData again when the session is lost: no loop", async () => {
  await openSession();
  act(() => lostHandler()(401));
  act(() => lostHandler()(401)); // a second report while already in error changes nothing
  await screen.findByRole("heading", { name: /We could not confirm who you are/ });
  expect(post).toHaveBeenCalledTimes(2); // chooser + entering the club, nothing after the loss
});

it("ignores a loss reported before the session opened", async () => {
  post.mockImplementation(() => new Promise(() => {})); // never answers
  renderGate();
  await screen.findByText("Loading…");
  act(() => lostHandler()(401));
  expect(screen.getByText("Loading…")).toBeInTheDocument();
});

function renderWithActions() {
  return render(
    <SessionProvider>
      <L10nProvider locale="en">
        <SessionGate>
          <Probe />
          <Actions />
        </SessionGate>
      </L10nProvider>
    </SessionProvider>,
  );
}

it("switches clubs with the same initData and opens the new club's session", async () => {
  const second = { ...CLUB, id: 2, title: "Second Club", locale: "uk" };
  post.mockImplementation(async (path: string, options?: { body?: { club_id?: number } }) => {
    if (path === "/api/session") return answer(200, { ...CHOOSER, clubs: [CLUB, second] });
    if (options?.body?.club_id === 2) {
      return answer(200, { ...SESSION, club: second, clubs: [CLUB, second], locale: "uk" });
    }
    return answer(200, { ...SESSION, clubs: [CLUB, second] });
  });
  renderWithActions();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:admin");
  fireEvent.click(screen.getByRole("button", { name: "switch" }));
  expect(await screen.findByText("ready:Natalia:Second Club:admin")).toBeInTheDocument();
  expect(post).toHaveBeenLastCalledWith("/api/session/club", {
    body: { init_data: "signed-init-data", club_id: 2 },
  });
});

it("goes back to the chooser with the known clubs and no new initData post", async () => {
  const second = { ...CLUB, id: 2, title: "Second Club" };
  post.mockImplementation(async (path: string) =>
    path === "/api/session"
      ? answer(200, { ...CHOOSER, clubs: [CLUB, second] })
      : answer(200, { ...SESSION, clubs: [CLUB, second] }),
  );
  renderWithActions();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:admin");
  fireEvent.click(screen.getByRole("button", { name: "chooser" }));
  expect(await screen.findByRole("heading", { name: "Choose a club" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Second Club/ })).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(2); // initData chooser + entering the club only
  expect(setSessionToken).toHaveBeenLastCalledWith(null);
});

it("applies the saved profile settings to the session without another request", async () => {
  post.mockImplementation(async (path: string) =>
    path === "/api/session" ? answer(200, { ...CHOOSER, clubs: [CLUB] }) : answer(200, SESSION),
  );
  renderWithActions();
  fireEvent.click(await screen.findByRole("button", { name: /Gossip Club/ }));
  await screen.findByText("ready:Natalia:Gossip Club:admin");
  fireEvent.click(screen.getByRole("button", { name: "apply" }));
  expect(await screen.findByText("uk")).toBeInTheDocument();
  expect(screen.getByTestId("display-name")).toHaveTextContent("Nat");
  expect(post).toHaveBeenCalledTimes(2);
});
