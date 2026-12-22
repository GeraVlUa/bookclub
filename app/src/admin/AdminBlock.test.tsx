import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { More } from "../tabs/More";

// Renders a screen under a chosen session, with no network. Presentation only: whether the
// server would honour an admin request is covered by the server's own tests.
function renderWithSession(ui: ReactNode, { isAdmin }: { isAdmin: boolean }, locale = "uk") {
  const value: SessionValue = {
    status: "ready",
    user: { id: 7, first_name: "Наталя", display_name: "Наталя", username: null, photo_url: null },
    club: { id: 1, title: "Gossip Club", locale, timezone: "Europe/Kyiv", tg_chat_id: null },
    isAdmin,
    locale,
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
  return render(
    <L10nProvider locale={locale}>
      <SessionContext value={value}>{ui}</SessionContext>
    </L10nProvider>,
  );
}

it("renders the admin block for an admin", () => {
  renderWithSession(<More />, { isAdmin: true });
  expect(screen.getByText(/нове читання/i)).toBeInTheDocument();
  expect(screen.getByText("тільки для вас")).toBeInTheDocument();
});

it("renders nothing of it for a plain member", () => {
  renderWithSession(<More />, { isAdmin: false });
  expect(screen.getByText("Наталя")).toBeInTheDocument(); // the tab itself did render
  expect(screen.queryByText(/нове читання/i)).not.toBeInTheDocument();
  expect(screen.queryByText("тільки для вас")).not.toBeInTheDocument();
});

it("shows the admin block in English too, and the name exactly as entered", () => {
  renderWithSession(<More />, { isAdmin: true }, "en");
  expect(screen.getByText("New reading")).toBeInTheDocument();
  expect(screen.getByText("Наталя")).toBeInTheDocument();
});

it("shows a whole emoji as the avatar initial, not half of it", () => {
  const value: SessionValue = {
    status: "ready",
    user: { id: 8, first_name: "👩‍👩‍👧 Mum", display_name: "👩‍👩‍👧 Mum", username: null, photo_url: null },
    club: { id: 1, title: "Gossip Club", locale: "en", timezone: "Europe/Kyiv", tg_chat_id: null },
    isAdmin: false,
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
  const { container } = render(
    <L10nProvider locale="en">
      <SessionContext value={value}>
        <More />
      </SessionContext>
    </L10nProvider>,
  );
  expect(container.querySelector(".av")).toHaveTextContent(/^👩‍👩‍👧$/);
});
