import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { UserSettings } from "./UserSettings";

vi.mock("../api/client", () => ({ api: { get: vi.fn(), patch: vi.fn() } }));

const CLUB = { id: 1, title: "Gossip Club", locale: "en", timezone: "Europe/Kyiv", tg_chat_id: null };

function renderSettings(over: Partial<Extract<SessionValue, { status: "ready" }>> = {}) {
  const applySettings = vi.fn();
  const openChooser = vi.fn();
  const onBack = vi.fn();
  const value: SessionValue = {
    status: "ready",
    user: { id: 7, first_name: "Natalia", display_name: "Natalia", username: null, photo_url: null },
    club: CLUB,
    clubs: [CLUB],
    canCreate: true,
    isAdmin: false,
    locale: "en",
    timezone: "Europe/Kyiv",
    error: null,
    retry: () => {},
    switchClub: async () => true,
    openChooser,
    createClub: async () => ({ ok: false }),
    applySettings,
    ...over,
  };
  render(
    <L10nProvider locale={value.locale}>
      <SessionContext value={value}>
        <UserSettings onBack={onBack} />
      </SessionContext>
    </L10nProvider>,
  );
  return { applySettings, openChooser, onBack };
}

beforeEach(() => {
  vi.mocked(api.get).mockReset();
  vi.mocked(api.patch).mockReset();
  vi.mocked(api.get).mockResolvedValue({
    data: ["UTC", "Europe/Kyiv", "Europe/Berlin"],
    response: { status: 200 },
  } as never);
});

it("saves the display name, language and time zone and applies them to the session", async () => {
  vi.mocked(api.patch).mockResolvedValue({
    data: { locale: "uk", timezone: "Europe/Berlin", display_name: "Nat" },
    response: { status: 200 },
  } as never);
  const { applySettings } = renderSettings();
  const name = screen.getByLabelText("Display name");
  expect(name).toHaveValue("Natalia");
  fireEvent.change(name, { target: { value: "  Nat  " } });
  fireEvent.click(screen.getByRole("radio", { name: "Українська" }));
  fireEvent.change(screen.getByLabelText("Time zone"), { target: { value: "Europe/Berlin" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

  expect(await screen.findByRole("status")).toHaveTextContent("Saved");
  expect(api.patch).toHaveBeenCalledWith("/api/users/me/settings", {
    body: { display_name: "Nat", locale: "uk", timezone: "Europe/Berlin" },
  });
  expect(applySettings).toHaveBeenCalledWith({
    locale: "uk",
    timezone: "Europe/Berlin",
    display_name: "Nat",
  });
});

it("offers only the server's time zones and keeps an unknown current value visible", async () => {
  renderSettings({ timezone: "America/New_York" });
  const select = screen.getByLabelText("Time zone") as HTMLSelectElement;
  await waitFor(() => expect(select.options).toHaveLength(4));
  expect([...select.options].map((o) => o.value)).toEqual([
    "America/New_York",
    "UTC",
    "Europe/Kyiv",
    "Europe/Berlin",
  ]);
});

it("reports a refused save without leaving the screen", async () => {
  vi.mocked(api.patch).mockResolvedValue({ data: undefined, response: { status: 422 } } as never);
  const { applySettings } = renderSettings();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Check the name and time zone and try again.",
  );
  expect(applySettings).not.toHaveBeenCalled();
});

it("goes back to the chooser from the settings", () => {
  const { openChooser } = renderSettings();
  fireEvent.click(screen.getByRole("button", { name: "Choose another club" }));
  expect(openChooser).toHaveBeenCalledTimes(1);
});
