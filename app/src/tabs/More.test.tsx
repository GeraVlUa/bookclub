import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext } from "../session";
import { readySession, testClub, testUser } from "../test-fixture";
import { More } from "./More";

const get = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { post: vi.fn(), get, patch: vi.fn(), del: vi.fn() } }));

const CLUB = testClub();

function renderMore(role: "owner" | "moderator" | "member", over: Parameters<typeof testUser>[0] = {}) {
  const value = readySession({
    role,
    club: CLUB,
    clubs: [CLUB],
    user: testUser({ first_name: "Наталя", ...over }),
  });
  return render(
    <L10nProvider locale="en">
      <SessionContext value={value}>
        <More />
      </SessionContext>
    </L10nProvider>,
  );
}

it("opens the new-reading form from the admin card, in place of the tab, and comes back", () => {
  renderMore("owner");
  fireEvent.click(screen.getByRole("button", { name: /new reading/i }));
  expect(screen.getByRole("button", { name: /publish reading/i })).toBeInTheDocument();
  expect(screen.getAllByRole("main")).toHaveLength(1); // swapped, not nested
  expect(screen.queryByText("Наталя")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /back/i }));
  expect(screen.getByText("Наталя")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /publish reading/i })).not.toBeInTheDocument();
});

it("gives a plain member no way to the form", () => {
  renderMore("member");
  expect(screen.queryByRole("button", { name: /new reading/i })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /publish reading/i })).not.toBeInTheDocument();
});

it("shows the profile name as first and last name together", () => {
  renderMore("member", { first_name: "Олена", last_name: "Шевченко" });
  expect(screen.getByText("Олена Шевченко")).toBeInTheDocument();
});

it("opens the user settings from More and comes back", async () => {
  get.mockImplementation(async (path: string) =>
    path === "/api/timezones"
      ? ({ data: ["UTC", "Europe/Kyiv"], response: { status: 200 } } as never)
      : ({ data: { email: null, email_verified: false, telegram_linked: false }, response: { status: 200 } } as never),
  );
  renderMore("member");
  fireEvent.click(screen.getByRole("button", { name: /profile and settings/i }));
  expect(await screen.findByRole("heading", { name: "Profile and settings" })).toBeInTheDocument();
  expect(screen.getAllByRole("main")).toHaveLength(1); // swapped, not nested
  expect(screen.queryByText("Наталя")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /back/i }));
  expect(screen.getByText("Наталя")).toBeInTheDocument();
});
