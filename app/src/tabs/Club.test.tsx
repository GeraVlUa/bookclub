import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { L10nProvider } from "../i18n";
import { SessionContext } from "../session";
import { readySession, testClub } from "../test-fixture";
import { Club } from "./Club";

vi.mock("../api/client", () => ({ api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), del: vi.fn() } }));

const CLUB = testClub();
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

function renderClub(role: "owner" | "moderator" | "member") {
  const value = readySession({ role, club: CLUB, clubs: [CLUB] });
  return render(
    <L10nProvider locale="en">
      <SessionContext value={value}>
        <Club />
      </SessionContext>
    </L10nProvider>,
  );
}

beforeEach(() => {
  vi.mocked(api.get).mockReset();
  vi.mocked(api.get).mockImplementation(async (path: string) =>
    path === "/api/timezones"
      ? ({ data: ["UTC", "Europe/Kyiv", "Europe/Berlin"], response: { status: 200 } } as never)
      : ({ data: SETTINGS, response: { status: 200 } } as never),
  );
});

it("shows the club header and the settings entry for an owner, and opens settings in place", async () => {
  renderClub("owner");
  expect(screen.getByRole("heading", { name: "Club" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /club settings/i }));
  expect(await screen.findByRole("heading", { name: "Club settings" })).toBeInTheDocument();
  expect(screen.getAllByRole("main")).toHaveLength(1);

  fireEvent.click(screen.getByRole("button", { name: /back/i }));
  expect(screen.getByRole("heading", { name: "Club" })).toBeInTheDocument();
});

it("shows the settings entry to a moderator as well", async () => {
  renderClub("moderator");
  expect(screen.getByRole("button", { name: /club settings/i })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /club settings/i }));
  expect(await screen.findByRole("heading", { name: "Club settings" })).toBeInTheDocument();
});

it("gives a plain member no way to the settings", () => {
  renderClub("member");
  expect(screen.getByRole("heading", { name: "Club" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /club settings/i })).not.toBeInTheDocument();
  expect(screen.getByText("Club life is coming soon")).toBeInTheDocument();
});
