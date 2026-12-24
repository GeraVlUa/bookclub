import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext } from "../session";
import { readySession, testClub, testUser } from "../test-fixture";
import { ClubSettings } from "./ClubSettings";

const get = vi.hoisted(() => vi.fn());
const patch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { get, patch, post: vi.fn(), del: vi.fn() } }));

const SETTINGS = {
  id: 1,
  title: "Gossip Club",
  locale: "en",
  timezone: "Europe/Kyiv",
  owner_id: 7,
  invite_code: "secret-code",
  invite_link: "https://t.me/bookclub_bot/app?startapp=join_secret-code",
  web_invite_link: "https://example.com/?join=secret-code",
  tg_chat_id: null,
  linked_chat_title: null,
};

function renderSettings(role: "owner" | "moderator" | "member" = "owner") {
  const value = readySession({
    role,
    user: testUser(),
    club: testClub(),
    clubs: [],
  });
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

  fireEvent.click(screen.getAllByRole("button", { name: "Copy link" })[0]);
  await waitFor(() => expect(writeText).toHaveBeenCalledWith(SETTINGS.invite_link));
  expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
});

it("says so when the clipboard is not available", async () => {
  stubClipboard(vi.fn().mockRejectedValue(new Error("denied")));
  renderSettings();
  await screen.findByLabelText("Invite link");
  fireEvent.click(screen.getAllByRole("button", { name: "Copy link" })[0]);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not copy. Select the link and copy it yourself.",
  );
});

it("saves the club's name, language and time zone", async () => {
  const updated = { ...SETTINGS, title: "New Club", locale: "ua", timezone: "UTC" };
  patch.mockResolvedValue({ data: updated, response: { status: 200 } });
  renderSettings();
  const name = await screen.findByLabelText("Club name");
  fireEvent.change(name, { target: { value: "  New Club  " } });
  fireEvent.click(screen.getByRole("radio", { name: "Українська" }));
  fireEvent.change(screen.getByLabelText("Time zone"), { target: { value: "UTC" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

  expect(await screen.findByRole("status")).toHaveTextContent("Saved");
  expect(patch).toHaveBeenCalledWith("/api/clubs/current", {
    body: { title: "New Club", locale: "ua", timezone: "UTC" },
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
    if (path === "/api/clubs/current/members") return { data: [], response: { status: 200 } };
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
  get.mockImplementation(async (path: string) => {
    if (path === "/api/clubs/current") return { data: SETTINGS, response: { status: 200 } };
    if (path === "/api/clubs/current/members") return { data: [], response: { status: 200 } };
    return {
      data: [{ tg_chat_id: -100, title: "Book Club" }],
      response: { status: 200 },
    };
  });
  patch.mockResolvedValue({ data: undefined, response: { status } });
  renderSettings();
  await screen.findByLabelText("Invite link");
  fireEvent.click(screen.getByRole("button", { name: "Link a group" }));
  fireEvent.click(await screen.findByRole("button", { name: /Book Club/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
});

it("unlinks the group", async () => {
  const linked = { ...SETTINGS, tg_chat_id: -100, linked_chat_title: "Book Club" };
  get.mockImplementation(async (path: string) =>
    path === "/api/clubs/current/members"
      ? { data: [], response: { status: 200 } }
      : { data: linked, response: { status: 200 } },
  );
  patch.mockResolvedValue({ data: SETTINGS, response: { status: 200 } });
  renderSettings();
  await screen.findByText("Linked to “Book Club”");
  fireEvent.click(screen.getByRole("button", { name: "Unlink group" }));
  expect(await screen.findByText(/No group linked yet/)).toBeInTheDocument();
  expect(patch).toHaveBeenCalledWith("/api/clubs/current/link", { body: { tg_chat_id: null } });
});

it("warns when the bot has been removed from the linked group, keeping the link", async () => {
  get.mockImplementation(async (path: string) =>
    path === "/api/clubs/current/members"
      ? { data: [], response: { status: 200 } }
      : { data: { ...SETTINGS, tg_chat_id: -100, linked_chat_title: null }, response: { status: 200 } },
  );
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
    if (path === "/api/clubs/current/members") return { data: [], response: { status: 200 } };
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

it("shows the browser invite link next to the Telegram one, and copies it", async () => {
  const writeText = stubClipboard();
  renderSettings();
  const web = await screen.findByLabelText("Web link");
  expect(web).toHaveValue(SETTINGS.web_invite_link);
  expect(
    screen.getByText("Works in any browser, no Telegram needed."),
  ).toBeInTheDocument();

  fireEvent.click(screen.getAllByRole("button", { name: "Copy link" })[1]);
  await waitFor(() => expect(writeText).toHaveBeenCalledWith(SETTINGS.web_invite_link));
  expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
});

it("shows the member list to the owner only", async () => {
  get.mockImplementation(async (path: string) => {
    if (path === "/api/clubs/current") return { data: SETTINGS, response: { status: 200 } };
    if (path === "/api/clubs/current/members") {
      return {
        data: [
          { user_id: 7, first_name: "Natalia", last_name: null, username: null, photo_url: null, role: "owner" },
          { user_id: 8, first_name: "Оля", last_name: null, username: "olya", photo_url: null, role: "member" },
        ],
        response: { status: 200 },
      };
    }
    return { data: [], response: { status: 200 } };
  });
  renderSettings("owner");
  expect(await screen.findByText("Natalia")).toBeInTheDocument();
  expect(screen.getByText("Оля")).toBeInTheDocument();
  expect(screen.getByText("@olya")).toBeInTheDocument();
  expect(screen.getAllByText("Owner")).toHaveLength(1);
  expect(screen.getByText("Member")).toBeInTheDocument();
  // The owner herself has no actions; only the other member does.
  expect(screen.getAllByRole("button", { name: "Remove" })).toHaveLength(1);
  expect(screen.getAllByRole("button", { name: "Make owner" })).toHaveLength(1);
  patch.mockResolvedValue({
    data: { user_id: 8, first_name: "Оля", last_name: null, username: "olya", photo_url: null, role: "moderator" },
    response: { status: 200 },
  });
  fireEvent.click(screen.getByRole("button", { name: "Make moderator" }));
  expect(await screen.findByRole("button", { name: "Make member" })).toBeInTheDocument();
  expect(patch).toHaveBeenCalledWith("/api/clubs/current/members/{user_id}", {
    params: { path: { user_id: 8 } },
    body: { role: "moderator" },
  });
});

it("hides member management from a moderator", async () => {
  get.mockImplementation(async (path: string) => {
    if (path === "/api/clubs/current") return { data: SETTINGS, response: { status: 200 } };
    return { data: [], response: { status: 200 } };
  });
  renderSettings("moderator");
  await screen.findByLabelText("Invite link");
  expect(screen.queryByText("members")).not.toBeInTheDocument();
  expect(get.mock.calls.map(([path]) => path)).not.toContain("/api/clubs/current/members");
});

it("explains that linking a group needs a connected Telegram account", async () => {
  renderSettings();
  await screen.findByText(/No group linked yet/);
  expect(
    screen.getByText("Linking a group needs your account connected to Telegram."),
  ).toBeInTheDocument();
});

it("keeps the group status read-only for a moderator, without the link buttons", async () => {
  get.mockResolvedValue({
    data: { ...SETTINGS, tg_chat_id: -100, linked_chat_title: "Book Club" },
    response: { status: 200 },
  });
  renderSettings("moderator");
  expect(await screen.findByText("Linked to “Book Club”")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Unlink group" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Link a group" })).not.toBeInTheDocument();
});
