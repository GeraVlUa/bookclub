import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext } from "../session";
import { readySession, testClub } from "../test-fixture";
import { ClubSwitcher } from "./ClubSwitcher";

const CLUB = testClub();
const SECOND = testClub({ id: 2, title: "Second Club", locale: "ua" });

function renderSwitcher({
  switchClub = vi.fn(async () => true),
  openChooser = vi.fn(),
}: {
  switchClub?: (clubId: number) => Promise<boolean>;
  openChooser?: () => void;
} = {}) {
  const onClose = vi.fn();
  const value = readySession({
    role: "owner",
    club: CLUB,
    clubs: [CLUB, SECOND],
    switchClub,
    openChooser,
  });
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

it("opens the create form from the sheet — anyone may create a club", () => {
  const { openChooser } = renderSwitcher();
  fireEvent.click(screen.getByRole("button", { name: /Create a club/ }));
  expect(openChooser).toHaveBeenCalledWith(true);
});

it("says so when switching fails, keeping the sheet open", async () => {
  const { onClose } = renderSwitcher({ switchClub: vi.fn(async () => false) });
  fireEvent.click(screen.getByRole("button", { name: /Second Club/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not switch clubs. Try again.",
  );
  expect(onClose).not.toHaveBeenCalled();
});
