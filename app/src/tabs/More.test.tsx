import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { api } from "../api/client";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { More } from "./More";

vi.mock("../api/client", () => ({ api: { post: vi.fn(), get: vi.fn(), patch: vi.fn() } }));

const CLUB = { id: 1, title: "Gossip Club", locale: "en", timezone: "Europe/Kyiv", tg_chat_id: null };

function renderMore(isAdmin: boolean) {
  const value: SessionValue = {
    status: "ready",
    user: { id: 7, first_name: "Наталя", username: null, photo_url: null },
    club: CLUB,
    isAdmin,
    locale: "en",
    timezone: "Europe/Kyiv",
    error: null,
    retry: () => {},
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

it("opens the club settings from the admin card and comes back", async () => {
  vi.mocked(api.get).mockResolvedValue({
    data: {
      id: 1,
      title: "Gossip Club",
      locale: "en",
      timezone: "Europe/Kyiv",
      invite_code: "secret-code",
      invite_link: "https://t.me/bot/app?startapp=join_secret-code",
      tg_chat_id: null,
      linked_chat_title: null,
    },
    response: { status: 200 },
  } as never);
  renderMore(true);
  fireEvent.click(screen.getByRole("button", { name: /club settings/i }));
  expect(await screen.findByRole("heading", { name: "Club settings" })).toBeInTheDocument();
  expect(screen.getAllByRole("main")).toHaveLength(1); // swapped, not nested
  expect(screen.queryByText("Наталя")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /back/i }));
  expect(screen.getByText("Наталя")).toBeInTheDocument();
});
