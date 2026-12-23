import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { Club } from "./Club";

vi.mock("../api/client", () => ({ api: { get: vi.fn(), patch: vi.fn() } }));

const CLUB = { id: 1, title: "Gossip Club", locale: "en", timezone: "Europe/Kyiv", tg_chat_id: null };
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

function renderClub(isAdmin: boolean) {
  const value: SessionValue = {
    status: "ready",
    user: { id: 7, first_name: "Natalia", display_name: "Natalia", username: null, photo_url: null },
    club: CLUB,
    clubs: [CLUB],
    canCreate: true,
    isAdmin,
    locale: "en",
    timezone: "Europe/Kyiv",
    error: null,
    retry: () => {},
    switchClub: async () => true,
    openChooser: () => {},
    createClub: async () => ({ ok: false }),
    applySettings: () => {},
  };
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

it("shows the club header and the admin settings entry, and opens settings in place", async () => {
  renderClub(true);
  expect(screen.getByRole("heading", { name: "Club" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /club settings/i }));
  expect(await screen.findByRole("heading", { name: "Club settings" })).toBeInTheDocument();
  expect(screen.getAllByRole("main")).toHaveLength(1);

  fireEvent.click(screen.getByRole("button", { name: /back/i }));
  expect(screen.getByRole("heading", { name: "Club" })).toBeInTheDocument();
});

it("gives a plain member no way to the settings", () => {
  renderClub(false);
  expect(screen.getByRole("heading", { name: "Club" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /club settings/i })).not.toBeInTheDocument();
  expect(screen.getByText("Club life is coming soon")).toBeInTheDocument();
});
