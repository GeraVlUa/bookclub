import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { ClubSwitcher } from "./ClubSwitcher";

const CLUB = { id: 1, title: "Gossip Club", locale: "en", timezone: "Europe/Kyiv", tg_chat_id: null };
const SECOND = { id: 2, title: "Second Club", locale: "ua", timezone: "Europe/Kyiv", tg_chat_id: null };

function renderSwitcher({
  switchClub = vi.fn(async () => true),
  openChooser = vi.fn(),
  canCreate = true,
}: {
  switchClub?: (clubId: number) => Promise<boolean>;
  openChooser?: () => void;
  canCreate?: boolean;
} = {}) {
  const onClose = vi.fn();
  const value: SessionValue = {
    status: "ready",
    user: { id: 7, first_name: "Natalia", display_name: "Natalia", username: null, photo_url: null },
    club: CLUB,
    clubs: [CLUB, SECOND],
    canCreate,
    isAdmin: true,
    locale: "en",
    timezone: "Europe/Kyiv",
    error: null,
    retry: () => {},
    switchClub,
    openChooser,
    createClub: async () => ({ ok: false }),
    applySettings: () => {},
  };
  render(
    <L10nProvider locale="en">
      <SessionContext value={value}>
        <ClubSwitcher onClose={onClose} />
      </SessionContext>
    </L10nProvider>,
  );
  return { onClose, switchClub, openChooser };
}

it("lists the clubs and switches to another one, then closes", async () => {
  const { onClose, switchClub } = renderSwitcher();
  expect(screen.getByRole("dialog", { name: "Your clubs" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Gossip Club/ })).toHaveAttribute("aria-current", "true");
  fireEvent.click(screen.getByRole("button", { name: /Second Club/ }));
  await waitFor(() => expect(switchClub).toHaveBeenCalledWith(2));
  await waitFor(() => expect(onClose).toHaveBeenCalled());
});

it("closes without switching when the current club is picked", () => {
  const { onClose, switchClub } = renderSwitcher();
  fireEvent.click(screen.getByRole("button", { name: /Gossip Club/ }));
  expect(switchClub).not.toHaveBeenCalled();
  expect(onClose).toHaveBeenCalled();
});

it("opens the create form from the sheet when the user may create clubs", () => {
  const { openChooser } = renderSwitcher();
  fireEvent.click(screen.getByRole("button", { name: /Create a club/ }));
  expect(openChooser).toHaveBeenCalledWith(true);
});

it("hides the create entry when the user may not create clubs", () => {
  renderSwitcher({ canCreate: false });
  expect(screen.queryByRole("button", { name: /Create a club/ })).not.toBeInTheDocument();
});

it("says so when switching fails, keeping the sheet open", async () => {
  const { onClose } = renderSwitcher({ switchClub: vi.fn(async () => false) });
  fireEvent.click(screen.getByRole("button", { name: /Second Club/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not switch clubs. Try again.",
  );
  expect(onClose).not.toHaveBeenCalled();
});
