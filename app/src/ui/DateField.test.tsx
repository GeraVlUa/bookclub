import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { DateField, DateTimeField } from "./DateField";

function session(locale = "en"): SessionValue {
  return {
    status: "ready",
    user: { id: 7, first_name: "Natalia", display_name: "Natalia", username: null, photo_url: null },
    club: { id: 1, title: "Gossip Club", locale, timezone: "Europe/Kyiv", tg_chat_id: null },
    clubs: [],
    canCreate: true,
    isAdmin: false,
    locale,
    timezone: "Europe/Kyiv",
    error: null,
    retry: () => {},
    switchClub: async () => false,
    openChooser: () => {},
    createClub: async () => ({ ok: false }),
    applySettings: () => {},
  };
}

function renderWithProviders(ui: React.ReactNode, locale = "en") {
  return render(
    <L10nProvider locale={locale}>
      <SessionContext value={session(locale)}>{ui}</SessionContext>
    </L10nProvider>,
  );
}

function DateHarness({
  initial = "",
  clearable = true,
  label = "When",
}: {
  initial?: string;
  clearable?: boolean;
  label?: string;
}) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <DateField label={label} value={value} onChange={setValue} clearable={clearable} />
      <output data-testid="value">{value}</output>
    </>
  );
}

function TimeHarness({ initial = "" }: { initial?: string }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <DateField label="Unused" value="" onChange={() => {}} />
      <DateTimeField
        dateLabel="Discussion date"
        timeLabel="Discussion time"
        date="2027-02-05"
        time={value}
        onDateChange={() => {}}
        onTimeChange={setValue}
      />
      <output data-testid="time">{value}</output>
    </>
  );
}

function pickDay(dialog: HTMLElement, day: number) {
  const buttons = within(dialog)
    .getAllByRole("button")
    .filter((button) => button.textContent === String(day) && button.getAttribute("aria-label")?.includes("2027"));
  fireEvent.click(buttons[0]);
}

beforeEach(() => {
  // No test depends on the wall clock.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 23, 12));
});

it("opens a calendar bottom sheet, picks a plain day, and closes", () => {
  renderWithProviders(<DateHarness />);
  fireEvent.click(screen.getByRole("button", { name: "When" }));
  const dialog = screen.getByRole("dialog", { name: "When" });
  expect(within(dialog).getByText("December 2026")).toBeInTheDocument();

  fireEvent.click(within(dialog).getByRole("button", { name: "Next month" }));
  expect(within(dialog).getByText("January 2027")).toBeInTheDocument();
  pickDay(dialog, 6);

  expect(screen.getByTestId("value")).toHaveTextContent("2027-01-06");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "When" })).toHaveTextContent("6 Jan 2027");
});

it("navigates to the previous month and starts on the month of the current value", () => {
  renderWithProviders(<DateHarness initial="2027-03-14" />);
  fireEvent.click(screen.getByRole("button", { name: "When" }));
  const dialog = screen.getByRole("dialog", { name: "When" });
  expect(within(dialog).getByText("March 2027")).toBeInTheDocument();
  expect(
    within(dialog).getByRole("button", { name: /March 14.*2027.*selected/i }),
  ).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole("button", { name: "Previous month" }));
  expect(within(dialog).getByText("February 2027")).toBeInTheDocument();
});

it("picks today without any zone shift", () => {
  renderWithProviders(<DateHarness />);
  fireEvent.click(screen.getByRole("button", { name: "When" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Today" }));
  expect(screen.getByTestId("value")).toHaveTextContent("2026-12-23");
});

it("clears the date and closes", () => {
  renderWithProviders(<DateHarness initial="2027-01-06" />);
  fireEvent.click(screen.getByRole("button", { name: "When" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Clear" }));
  expect(screen.getByTestId("value")).toBeEmptyDOMElement();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("hides Clear when the field is not clearable", () => {
  renderWithProviders(<DateHarness initial="2027-01-06" clearable={false} />);
  fireEvent.click(screen.getByRole("button", { name: "When" }));
  expect(within(screen.getByRole("dialog")).queryByRole("button", { name: "Clear" })).not.toBeInTheDocument();
});

it("closes on Escape and on a backdrop click", () => {
  renderWithProviders(<DateHarness />);
  fireEvent.click(screen.getByRole("button", { name: "When" }));
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "When" }));
  const backdrop = screen.getByRole("dialog").parentElement!;
  fireEvent.click(backdrop);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("renders the calendar and its controls in Ukrainian", () => {
  renderWithProviders(<DateHarness />, "ua");
  fireEvent.click(screen.getByRole("button", { name: "When" }));
  const dialog = screen.getByRole("dialog", { name: "When" });
  expect(within(dialog).getByRole("button", { name: "Попередній місяць" })).toBeInTheDocument();
  expect(within(dialog).getByRole("button", { name: "Наступний місяць" })).toBeInTheDocument();
  expect(within(dialog).getByRole("button", { name: "Сьогодні" })).toBeInTheDocument();
  expect(within(dialog).getByRole("button", { name: "Очистити" })).toBeInTheDocument();
});

it("picks an hour and a minute for a plain HH:MM time", () => {
  renderWithProviders(<TimeHarness />);
  fireEvent.click(screen.getByRole("button", { name: "Discussion time" }));
  const dialog = screen.getByRole("dialog", { name: "Discussion time" });
  fireEvent.change(within(dialog).getByLabelText("Hour"), { target: { value: "18" } });
  fireEvent.change(within(dialog).getByLabelText("Minute"), { target: { value: "30" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Done" }));
  expect(screen.getByTestId("time")).toHaveTextContent("18:30");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("clears a time and closes on Escape", () => {
  renderWithProviders(<TimeHarness initial="09:05" />);
  const trigger = screen.getByRole("button", { name: "Discussion time" });
  expect(trigger).toHaveTextContent("09:05");
  fireEvent.click(trigger);
  const dialog = screen.getByRole("dialog", { name: "Discussion time" });
  expect(within(dialog).getByLabelText("Hour")).toHaveValue("09");
  expect(within(dialog).getByLabelText("Minute")).toHaveValue("05");
  fireEvent.click(within(dialog).getByRole("button", { name: "Clear" }));
  expect(screen.getByTestId("time")).toBeEmptyDOMElement();

  fireEvent.click(trigger);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});
