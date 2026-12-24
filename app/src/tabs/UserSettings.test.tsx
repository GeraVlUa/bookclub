import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { L10nProvider } from "../i18n";
import { SessionContext } from "../session";
import { readySession, testUser, type ReadySession } from "../test-fixture";
import { UserSettings } from "./UserSettings";

const get = vi.hoisted(() => vi.fn());
const patch = vi.hoisted(() => vi.fn());
const post = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { get, post, patch, del: vi.fn() } }));

function renderSettings(over: Partial<ReadySession> = {}) {
  const applySettings = vi.fn();
  const openChooser = vi.fn();
  const logout = vi.fn(async () => {});
  const onBack = vi.fn();
  const value = readySession({
    user: testUser(),
    applySettings,
    openChooser,
    logout,
    ...over,
  });
  render(
    <L10nProvider locale={value.locale}>
      <SessionContext value={value}>
        <UserSettings onBack={onBack} />
      </SessionContext>
    </L10nProvider>,
  );
  return { applySettings, openChooser, logout, onBack };
}

const NO_ACCOUNT = { email: null, email_verified: false, telegram_linked: false };

beforeEach(() => {
  get.mockReset();
  patch.mockReset();
  post.mockReset();
  get.mockImplementation(async (path: string) => {
    if (path === "/api/timezones") {
      return { data: ["UTC", "Europe/Kyiv", "Europe/Berlin"], response: { status: 200 } };
    }
    return { data: NO_ACCOUNT, response: { status: 200 } };
  });
});

afterEach(() => {
  delete window.Telegram;
});

it("saves the first and last name, language and time zone, and applies them to the session", async () => {
  patch.mockResolvedValue({
    data: { locale: "ua", timezone: "Europe/Berlin", first_name: "Nat", last_name: "K" },
    response: { status: 200 },
  });
  const { applySettings } = renderSettings();
  const first = screen.getByLabelText("First name");
  expect(first).toHaveValue("Natalia");
  fireEvent.change(first, { target: { value: "  Nat  " } });
  fireEvent.change(screen.getByLabelText("Last name"), { target: { value: "K" } });
  fireEvent.click(screen.getByRole("radio", { name: "Українська" }));
  fireEvent.change(screen.getByLabelText("Time zone"), { target: { value: "Europe/Berlin" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

  expect(await screen.findByRole("status")).toHaveTextContent("Saved");
  expect(patch).toHaveBeenCalledWith("/api/users/me/settings", {
    body: { first_name: "Nat", last_name: "K", locale: "ua", timezone: "Europe/Berlin" },
  });
  expect(applySettings).toHaveBeenCalledWith({
    locale: "ua",
    timezone: "Europe/Berlin",
    first_name: "Nat",
    last_name: "K",
  });
});

it("sends an empty last name as null", async () => {
  patch.mockResolvedValue({
    data: { locale: "en", timezone: "UTC", first_name: "Natalia", last_name: null },
    response: { status: 200 },
  });
  renderSettings({ user: testUser({ first_name: "Natalia", last_name: "Ivanenko" }) });
  fireEvent.change(screen.getByLabelText("Last name"), { target: { value: "   " } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await screen.findByRole("status");
  expect(patch).toHaveBeenCalledWith("/api/users/me/settings", {
    body: { first_name: "Natalia", last_name: null, locale: "en", timezone: "Europe/Kyiv" },
  });
});

it("offers only the server's time zones and keeps an unknown current value visible", async () => {
  renderSettings({ timezone: "America/New_York" });
  const select = screen.getByLabelText("Time zone") as HTMLSelectElement;
  await waitFor(() => expect(select.options).toHaveLength(4));
  expect([...select.options].map((o) => o.value)).toEqual([
    "America/New_York",
    "UTC",
    "Europe/Kyiv",
    "Europe/Berlin",
  ]);
});

it("reports a refused save without leaving the screen", async () => {
  patch.mockResolvedValue({ data: undefined, response: { status: 422 } });
  const { applySettings } = renderSettings();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Check the name and time zone and try again.",
  );
  expect(applySettings).not.toHaveBeenCalled();
});

it("shows the account state: a confirmed email and a connected Telegram", async () => {
  get.mockImplementation(async (path: string) => {
    if (path === "/api/timezones") {
      return { data: ["UTC", "Europe/Kyiv"], response: { status: 200 } };
    }
    return {
      data: { email: "nat@example.com", email_verified: true, telegram_linked: true },
      response: { status: 200 },
    };
  });
  renderSettings();
  expect(await screen.findByText(/nat@example.com/)).toBeInTheDocument();
  expect(screen.getByText(/email confirmed/)).toBeInTheDocument();
  expect(screen.getByText("Telegram connected")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Add email" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Connect Telegram" })).not.toBeInTheDocument();
});

it("offers the add-email form when there is no email, and says what happened", async () => {
  post.mockResolvedValue({ data: { message: "ok" }, response: { status: 201 } });
  renderSettings();
  expect(await screen.findByText("No email yet")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nat@example.com" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-enough" } });
  fireEvent.click(screen.getByRole("button", { name: "Add email" }));

  expect(await screen.findByRole("status")).toHaveTextContent(
    "We sent a confirmation email to nat@example.com.",
  );
  expect(post).toHaveBeenCalledWith("/api/users/me/email", {
    body: { email: "nat@example.com", password: "long-enough" },
  });
});

it("says so when the email is already registered", async () => {
  post.mockResolvedValue({ data: undefined, response: { status: 409 } });
  renderSettings();
  await screen.findByText("No email yet");
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "taken@example.com" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-enough" } });
  fireEvent.click(screen.getByRole("button", { name: "Add email" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("This email is already registered.");
});

it("lets an unconfirmed email ask for a new confirmation", async () => {
  get.mockImplementation(async (path: string) => {
    if (path === "/api/timezones") {
      return { data: ["UTC"], response: { status: 200 } };
    }
    return {
      data: { email: "nat@example.com", email_verified: false, telegram_linked: false },
      response: { status: 200 },
    };
  });
  post.mockResolvedValue({ data: { message: "on its way" }, response: { status: 202 } });
  renderSettings();
  expect(await screen.findByText(/email not confirmed yet/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Send a new confirmation email" }));
  expect(await screen.findByRole("status")).toHaveTextContent(
    "If this address needs confirmation, a new email is on its way.",
  );
  expect(post).toHaveBeenCalledWith("/api/auth/resend-verification", {
    body: { email: "nat@example.com" },
  });
});

it("creates a Telegram link on request and shows it to open in Telegram", async () => {
  get.mockImplementation(async (path: string) => {
    if (path === "/api/timezones") {
      return { data: ["UTC"], response: { status: 200 } };
    }
    return { data: NO_ACCOUNT, response: { status: 200 } };
  });
  post.mockResolvedValue({
    data: { link: "https://t.me/bookclub_bot/app?startapp=link_abc" },
    response: { status: 200 },
  });
  renderSettings();
  fireEvent.click(await screen.findByRole("button", { name: "Connect Telegram" }));

  expect(await screen.findByDisplayValue("https://t.me/bookclub_bot/app?startapp=link_abc")).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith("/api/users/me/telegram/link");
  expect(screen.getByText("Open this link in Telegram to connect the account.")).toBeInTheDocument();
});

it("offers a sign-out button in a browser", async () => {
  const { logout } = renderSettings();
  fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
  expect(logout).toHaveBeenCalled();
});

it("offers no sign-out inside Telegram, which signs in on every launch", async () => {
  window.Telegram = {
    WebApp: {
      initData: "signed",
      expand: vi.fn(),
      setHeaderColor: vi.fn(),
      setBackgroundColor: vi.fn(),
      setBottomBarColor: vi.fn(),
    },
  };
  renderSettings();
  await screen.findByRole("heading", { name: "Profile and settings" });
  expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
});

it("goes back to the chooser from the settings", () => {
  const { openChooser } = renderSettings();
  fireEvent.click(screen.getByRole("button", { name: "Choose another club" }));
  expect(openChooser).toHaveBeenCalledTimes(1);
});
