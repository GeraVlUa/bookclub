import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { More } from "./More";

vi.mock("../api/client", () => ({ api: { post: vi.fn(), get: vi.fn(), patch: vi.fn() } }));

const CLUB = { id: 1, title: "Gossip Club", locale: "en", timezone: "Europe/Kyiv", tg_chat_id: null };

function renderMore(isAdmin: boolean) {
  const value: SessionValue = {
    status: "ready",
    user: { id: 7, first_name: "Наталя", display_name: "Наталя", username: null, photo_url: null },
    club: CLUB,
    clubs: [CLUB],
    isAdmin,
    canCreate: true,
    locale: "en",
    timezone: "Europe/Kyiv",
    error: null,
    retry: () => {},
    switchClub: async () => false,
    openChooser: () => {},
    createClub: async () => ({ ok: false }),
    applySettings: () => {},
  };
  return render(
    <L10nProvider locale="en">
      <SessionContext value={value}>
        <More />
      </SessionContext>
    </L10nProvider>,
  );
}

it("opens the new-reading form from the admin card, in place of the tab, and comes back", () => {
  renderMore(true);
  fireEvent.click(screen.getByRole("button", { name: /new reading/i }));
  expect(screen.getByRole("button", { name: /publish reading/i })).toBeInTheDocument();
  expect(screen.getAllByRole("main")).toHaveLength(1); // swapped, not nested
  expect(screen.queryByText("Наталя")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /back/i }));
  expect(screen.getByText("Наталя")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /publish reading/i })).not.toBeInTheDocument();
});

it("gives a plain member no way to the form", () => {
  renderMore(false);
  expect(screen.queryByRole("button", { name: /new reading/i })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /publish reading/i })).not.toBeInTheDocument();
});

it("opens the user settings from More and comes back", () => {
  renderMore(false);
  fireEvent.click(screen.getByRole("button", { name: /profile and settings/i }));
  expect(screen.getByRole("heading", { name: "Profile and settings" })).toBeInTheDocument();
  expect(screen.getAllByRole("main")).toHaveLength(1); // swapped, not nested
  expect(screen.queryByText("Наталя")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /back/i }));
  expect(screen.getByText("Наталя")).toBeInTheDocument();
});
