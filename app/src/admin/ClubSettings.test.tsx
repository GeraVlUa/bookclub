import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { ClubSettings } from "./ClubSettings";

const get = vi.hoisted(() => vi.fn());
const patch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { get, patch } }));

const SETTINGS = {
  id: 1,
  title: "Gossip Club",
  locale: "en",
  timezone: "Europe/Kyiv",
  invite_code: "secret-code",
  invite_link: "https://t.me/bookclub_bot/app?startapp=join_secret-code",
  tg_chat_id: null,
  linked_chat_title: null,
};

function renderSettings() {
  const value: SessionValue = {
    status: "ready",
    user: { id: 7, first_name: "Natalia", display_name: "Natalia", username: null, photo_url: null },
    club: {
      id: 1,
      title: "Gossip Club",
      locale: "en",
      timezone: "Europe/Kyiv",
      tg_chat_id: null,
    },
    isAdmin: true,
    locale: "en",
    timezone: "Europe/Kyiv",
    error: null,
    retry: () => {},
    clubs: [],
    canCreate: true,
    switchClub: async () => false,
    openChooser: () => {},
    createClub: async () => ({ ok: false }),
    applySettings: () => {},
  };
  const onBack = vi.fn();
  render(
    <L10nProvider locale="en">
      <SessionContext value={value}>
        <ClubSettings onBack={onBack} />
      </SessionContext>
    </L10nProvider>,
  );
  return { onBack };
}

function stubClipboard(writeText = vi.fn().mockResolvedValue(undefined)) {
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText },
    configurable: true,
  });
  return writeText;
}

beforeEach(() => {
  get.mockReset();
  patch.mockReset();
  get.mockImplementation(async (path: string) =>
    path === "/api/clubs/current"
      ? { data: SETTINGS, response: { status: 200 } }
      : { data: [], response: { status: 200 } },
  );
});

afterEach(() => {
  // @ts-expect-error jsdom does not define clipboard by default
  delete navigator.clipboard;
});

it("shows the invite link and copies it", async () => {
  const writeText = stubClipboard();
  renderSettings();
  const field = await screen.findByLabelText("Invite link");
  expect(field).toHaveValue(SETTINGS.invite_link);
  expect(screen.getByText("Anyone with this link can join the club.")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledWith(SETTINGS.invite_link));
  expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
});

it("says so when the clipboard is not available", async () => {
  stubClipboard(vi.fn().mockRejectedValue(new Error("denied")));
  renderSettings();
  await screen.findByLabelText("Invite link");
  fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not copy. Select the link and copy it yourself.",
  );
});

it("saves the club's name, language and time zone", async () => {
  const updated = { ...SETTINGS, title: "New Club", locale: "uk", timezone: "UTC" };
  patch.mockResolvedValue({ data: updated, response: { status: 200 } });
  renderSettings();
  const name = await screen.findByLabelText("Club name");
  fireEvent.change(name, { target: { value: "  New Club  " } });
  fireEvent.click(screen.getByRole("radio", { name: "Українська" }));
  fireEvent.change(screen.getByLabelText("Time zone"), { target: { value: "UTC" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

  expect(await screen.findByRole("status")).toHaveTextContent("Saved");
  expect(patch).toHaveBeenCalledWith("/api/clubs/current", {
    body: { title: "New Club", locale: "uk", timezone: "UTC" },
  });
});

it("keeps the save button disabled until the name and zone are filled", async () => {
  renderSettings();
  const name = await screen.findByLabelText("Club name");
  const button = screen.getByRole("button", { name: "Save changes" });
  expect(button).toBeEnabled();
  fireEvent.change(name, { target: { value: "   " } });
  expect(button).toBeDisabled();
});

it("explains a refused save from the status alone", async () => {
  patch.mockResolvedValue({ data: undefined, response: { status: 403 } });
  renderSettings();
  await screen.findByLabelText("Club name");
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "You no longer have admin rights for this club.",
  );
});

it("links a group from the list of chats the bot is in and the caller administers", async () => {
  const linked = {
    ...SETTINGS,
    tg_chat_id: -100,
    linked_chat_title: "Book Club",
  };
  get.mockImplementation(async (path: string) => {
    if (path === "/api/clubs/current") return { data: SETTINGS, response: { status: 200 } };
    return {
      data: [{ tg_chat_id: -100, title: "Book Club" }],
      response: { status: 200 },
    };
  });
  patch.mockResolvedValue({ data: linked, response: { status: 200 } });
  renderSettings();
  await screen.findByLabelText("Invite link");
  fireEvent.click(screen.getByRole("button", { name: "Link a group" }));

  expect(await screen.findByRole("heading", { name: "Link a group" })).toBeInTheDocument();
  fireEvent.click(await screen.findByRole("button", { name: /Book Club/ }));

  expect(await screen.findByText("Linked to “Book Club”")).toBeInTheDocument();
  expect(patch).toHaveBeenCalledWith("/api/clubs/current/link", {
    body: { tg_chat_id: -100 },
  });
  expect(screen.getByRole("button", { name: "Unlink group" })).toBeInTheDocument();
});

it("says how to get a group into the list when there is none, and refreshes", async () => {
  get.mockImplementation(async (path: string) =>
    path === "/api/clubs/current"
      ? { data: SETTINGS, response: { status: 200 } }
      : { data: [], response: { status: 200 } },
  );
  renderSettings();
  await screen.findByLabelText("Invite link");
  fireEvent.click(screen.getByRole("button", { name: "Link a group" }));
  expect(await screen.findByRole("heading", { name: "No groups to link" })).toBeInTheDocument();
  expect(
    screen.getByText(
      "Add the bot to a Telegram group where you are an admin, then come back here.",
    ),
  ).toBeInTheDocument();

  const before = get.mock.calls.length;
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await waitFor(() => expect(get.mock.calls.length).toBe(before + 1));
});

it.each([
  [403, "You do not administer that group in Telegram."],
  [404, "The bot is not in that group anymore. Add it to the group and try again."],
  [409, "That group is already linked to another club."],
  [500, "Could not update the group link. Try again."],
])("maps a %i when linking a group", async (status, message) => {
  get.mockImplementation(async (path: string) =>
    path === "/api/clubs/current"
      ? { data: SETTINGS, response: { status: 200 } }
      : { data: [{ tg_chat_id: -100, title: "Book Club" }], response: { status: 200 } },
  );
  patch.mockResolvedValue({ data: undefined, response: { status } });
  renderSettings();
  await screen.findByLabelText("Invite link");
  fireEvent.click(screen.getByRole("button", { name: "Link a group" }));
  fireEvent.click(await screen.findByRole("button", { name: /Book Club/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
});

it("unlinks the group", async () => {
  const linked = { ...SETTINGS, tg_chat_id: -100, linked_chat_title: "Book Club" };
  get.mockResolvedValue({ data: linked, response: { status: 200 } });
  patch.mockResolvedValue({ data: SETTINGS, response: { status: 200 } });
  renderSettings();
  await screen.findByText("Linked to “Book Club”");
  fireEvent.click(screen.getByRole("button", { name: "Unlink group" }));
  expect(await screen.findByText(/No group linked yet/)).toBeInTheDocument();
  expect(patch).toHaveBeenCalledWith("/api/clubs/current/link", { body: { tg_chat_id: null } });
});

it("warns when the bot has been removed from the linked group, keeping the link", async () => {
  get.mockResolvedValue({
    data: { ...SETTINGS, tg_chat_id: -100, linked_chat_title: null },
    response: { status: 200 },
  });
  renderSettings();
  expect(
    await screen.findByText("Linked to a group, but the bot is not in it right now."),
  ).toBeInTheDocument();
  expect(
    screen.getByText(
      "The bot is not in the linked group right now. Add it back to resume announcements.",
    ),
  ).toBeInTheDocument();
});

it("shows a retry when the settings cannot be loaded, and recovers", async () => {
  let failed = true;
  get.mockImplementation(async (path: string) => {
    if (path === "/api/timezones") return { data: [], response: { status: 200 } };
    if (path === "/api/clubs/current" && failed) return { data: undefined, response: { status: 500 } };
    return { data: SETTINGS, response: { status: 200 } };
  });
  renderSettings();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not load the club settings. Check your connection and try again.",
  );
  failed = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByLabelText("Invite link")).toHaveValue(SETTINGS.invite_link);
});

it("goes back from the group picker without changing anything", async () => {
  renderSettings();
  await screen.findByLabelText("Invite link");
  fireEvent.click(screen.getByRole("button", { name: "Link a group" }));
  await screen.findByRole("heading", { name: "Link a group" });
  fireEvent.click(screen.getByRole("button", { name: "Back" }));
  expect(await screen.findByRole("heading", { name: "Club settings" })).toBeInTheDocument();
  expect(patch).not.toHaveBeenCalled();
});
