import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, setSessionLostHandler, setSessionToken } from "./api/client";
import { L10nProvider, useT } from "./i18n";
import { SessionProvider, useSession } from "./session";
import { SessionGate } from "./ui/Gate";

vi.mock("./api/client", () => ({
  api: { post: vi.fn(), get: vi.fn() },
  setSessionToken: vi.fn(),
  setSessionLostHandler: vi.fn(),
}));

const post = vi.mocked(api.post) as unknown as ReturnType<typeof vi.fn>;

const MEMBER = { id: 7, first_name: "Natalia", username: null, photo_url: null };

function answer(status: number, data?: unknown) {
  return { data, response: { status } };
}

function Probe() {
  const { status, member, isAdmin, timezone } = useSession();
  const t = useT();
  return (
    <>
      <p>
        {status}:{member?.first_name ?? "nobody"}:{isAdmin ? "admin" : "plain"}
      </p>
      <p data-testid="word">{t("more-title")}</p>
      <p data-testid="zone">{timezone ?? "no zone yet"}</p>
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

function telegram(initData: string) {
  window.Telegram = {
    WebApp: {
      initData,
      expand: vi.fn(),
      setHeaderColor: vi.fn(),
      setBackgroundColor: vi.fn(),
      setBottomBarColor: vi.fn(),
    },
  };
}

beforeEach(() => {
  telegram("signed-init-data");
});

afterEach(() => {
  vi.clearAllMocks();
  delete window.Telegram;
});

it("posts initData once on mount, hands the token to the client and exposes the member", async () => {
  post.mockResolvedValue(
    answer(200, { member: MEMBER, is_admin: true, locale: "en", timezone: "UTC", token: "jwt.value" }),
  );
  renderGate(true); // StrictMode double-runs effects; still one request

  expect(await screen.findByText("ready:Natalia:admin")).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith("/api/session", { body: { init_data: "signed-init-data" } });
  expect(setSessionToken).toHaveBeenCalledWith("jwt.value");
});

it("does not store the token anywhere in the browser", async () => {
  post.mockResolvedValue(answer(200, { member: MEMBER, is_admin: false, locale: "en", timezone: "UTC", token: "jwt.value" }));
  renderGate();
  await screen.findByText("ready:Natalia:plain");
  expect(JSON.stringify({ ...localStorage })).not.toContain("jwt.value");
  expect(JSON.stringify({ ...sessionStorage })).not.toContain("jwt.value");
});

it("exposes the club's timezone from the session", async () => {
  post.mockResolvedValue(
    answer(200, { member: MEMBER, is_admin: false, locale: "en", timezone: "Europe/Kyiv", token: "t" }),
  );
  renderGate();
  await screen.findByText("ready:Natalia:plain");
  expect(screen.getByTestId("zone")).toHaveTextContent("Europe/Kyiv");
});

it("uses the locale the server returns", async () => {
  post.mockResolvedValue(answer(200, { member: MEMBER, is_admin: false, locale: "uk", timezone: "UTC", token: "t" }));
  renderGate();
  await screen.findByText("ready:Natalia:plain");
  expect(screen.getByTestId("word")).toHaveTextContent("Ще");
});

it.each([
  [401, /We could not confirm who you are/],
  [403, /This app is for club members/],
  [503, /The club is not set up yet/],
  [500, /Something went wrong/],
])("status %i shows its own explanation", async (status, title) => {
  post.mockResolvedValue(answer(status));
  renderGate();
  expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
  expect(setSessionToken).not.toHaveBeenCalled();
});

it("shows a retry affordance when the call fails, and retrying recovers", async () => {
  post.mockRejectedValueOnce(new TypeError("network down"));
  post.mockResolvedValueOnce(
    answer(200, { member: MEMBER, is_admin: false, locale: "en", timezone: "UTC", token: "jwt.value" }),
  );
  renderGate();

  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));

  expect(await screen.findByText("ready:Natalia:plain")).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(2);
});

it("offers no retry to someone who is not in the group, or whose initData is invalid", async () => {
  post.mockResolvedValue(answer(403));
  const { unmount } = renderGate();
  await screen.findByRole("heading", { name: /club members/ });
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  unmount();

  post.mockResolvedValue(answer(401));
  renderGate();
  await screen.findByRole("heading", { name: /confirm who you are/ });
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

it("shows the generic failure, not a blank page, when the Telegram script is missing", async () => {
  // Same state as a script blocked or offline: window.Telegram never appears.
  delete window.Telegram;
  renderGate();
  expect(await screen.findByRole("heading", { name: /Something went wrong/ })).toBeInTheDocument();
});

it("still opens the app when a chrome call throws, as on a client older than Bot API 6.9", async () => {
  post.mockResolvedValue(answer(200, { member: MEMBER, is_admin: false, locale: "en", timezone: "UTC", token: "t" }));
  window.Telegram!.WebApp!.setHeaderColor = () => {
    throw new Error("WebAppHeaderColorKeyInvalid");
  };
  renderGate();
  expect(await screen.findByText("ready:Natalia:plain")).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(1);
});

it("still opens the app when expand throws", async () => {
  post.mockResolvedValue(answer(200, { member: MEMBER, is_admin: false, locale: "en", timezone: "UTC", token: "t" }));
  window.Telegram!.WebApp!.expand = () => {
    throw new Error("boom");
  };
  renderGate();
  expect(await screen.findByText("ready:Natalia:plain")).toBeInTheDocument();
});

// The token lives six hours and membership is re-checked on every request, so a session can end
// after it opened. The client reports it; the gate must then say why, not leave her on a screen
// whose every save fails with "check your connection".
function lostHandler(): (status: 401 | 403) => void {
  const calls = vi.mocked(setSessionLostHandler).mock.calls.filter(([handler]) => handler !== null);
  return calls[calls.length - 1][0]!;
}

async function openSession() {
  post.mockResolvedValue(answer(200, { member: MEMBER, is_admin: false, locale: "en", timezone: "UTC", token: "jwt.value" }));
  renderGate();
  await screen.findByText("ready:Natalia:plain");
}

it("shows the left-the-club screen when the session is lost to a 403, and drops the token", async () => {
  await openSession();
  act(() => lostHandler()(403));
  expect(await screen.findByRole("heading", { name: /This app is for club members/ })).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument(); // opening again cannot fix it
  expect(setSessionToken).toHaveBeenLastCalledWith(null);
});

it("shows the could-not-confirm screen when the session is lost to a 401", async () => {
  await openSession();
  act(() => lostHandler()(401));
  expect(await screen.findByRole("heading", { name: /We could not confirm who you are/ })).toBeInTheDocument();
});

it("does not post initData again when the session is lost: no loop", async () => {
  await openSession();
  act(() => lostHandler()(401));
  act(() => lostHandler()(403)); // a second report while already in error changes nothing
  await screen.findByRole("heading", { name: /We could not confirm who you are/ });
  expect(post).toHaveBeenCalledTimes(1);
});

it("ignores a loss reported before the session opened", async () => {
  post.mockImplementation(() => new Promise(() => {})); // never answers
  renderGate();
  await screen.findByText("Loading…");
  act(() => lostHandler()(403));
  expect(screen.getByText("Loading…")).toBeInTheDocument();
});
