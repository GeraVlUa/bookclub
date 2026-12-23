import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { L10nProvider } from "./i18n";
import { Tabs } from "./main";
import { SessionContext, type SessionValue } from "./session";

const get = vi.hoisted(() => vi.fn());
vi.mock("./api/client", () => ({
  api: { get, post: vi.fn(), patch: vi.fn(), del: vi.fn() },
}));

const YEAR = new Date().getFullYear();

function session(clubId: number): SessionValue {
  const club = { id: clubId, title: `Club ${clubId}`, locale: "en", timezone: "Europe/Kyiv", tg_chat_id: null };
  return {
    status: "ready",
    user: { id: 7, first_name: "Natalia", display_name: "Natalia", username: null, photo_url: null },
    club,
    clubs: [club],
    canCreate: true,
    isAdmin: false,
    locale: "en",
    timezone: "Europe/Kyiv",
    error: null,
    retry: () => {},
    switchClub: async () => false,
    openChooser: () => {},
    createClub: async () => ({ ok: false }),
    applySettings: () => {},
  };
}

function renderTabs(clubId = 1) {
  const ui = (id: number) => (
    <L10nProvider locale="en">
      <SessionContext value={session(id)}>
        <Tabs />
      </SessionContext>
    </L10nProvider>
  );
  const view = render(ui(clubId));
  return { ...view, rerenderWithClub: (id: number) => view.rerender(ui(id)) };
}

beforeEach(() => {
  get.mockReset();
  get.mockImplementation(async (path: string) => {
    if (path === "/api/home") return { data: { readings: [] }, response: { status: 200 } };
    if (path === "/api/books") {
      return {
        data: {
          items: [],
          total: 0,
          page: 1,
          page_size: 24,
          counts: { read: 0, reading: 0, own: 0 },
          years: [],
        },
        response: { status: 200 },
      };
    }
    if (path === "/api/books/stats") {
      return {
        data: {
          books_read: 0,
          pages_read: 0,
          discussions: 0,
          monthly: Array(12).fill(0),
          best_month: null,
          best_month_count: 0,
        },
        response: { status: 200 },
      };
    }
    return { data: new Blob(["x"]), response: { status: 200 } };
  });
});

it("shows the five tabs in the mockup order and opens Reading first", async () => {
  renderTabs();
  const bar = screen.getByRole("navigation");
  const names = within(bar)
    .getAllByRole("button")
    .map((button) => (button.textContent ?? "").replace(/^\W+/, ""));
  expect(names).toEqual(["Shelf", "Club", "Reading", "Thoughts", "More"]);
  expect(within(bar).getByRole("button", { name: "Reading" })).toHaveAttribute("aria-current", "page");
  expect(await screen.findByRole("heading", { name: "Reading" })).toBeInTheDocument();
});

it("switches to Shelf, Club and the Thoughts placeholder without nesting a second main", async () => {
  renderTabs();
  const bar = screen.getByRole("navigation");

  fireEvent.click(within(bar).getByRole("button", { name: "Shelf" }));
  expect(await screen.findByRole("heading", { name: "Your shelf" })).toBeInTheDocument();
  expect(within(bar).getByRole("button", { name: "Shelf" })).toHaveAttribute("aria-current", "page");
  expect(get.mock.calls.filter(([path]) => path === "/api/books")).toHaveLength(1);
  expect(get.mock.calls.find(([path]) => path === "/api/books")?.[1]?.params?.query).toMatchObject({
    from: `${YEAR}-01-01`,
    to: `${YEAR}-12-31`,
  });

  fireEvent.click(within(bar).getByRole("button", { name: "Club" }));
  expect(screen.getByRole("heading", { name: "Club" })).toBeInTheDocument();
  expect(screen.getAllByRole("main")).toHaveLength(1);

  fireEvent.click(within(bar).getByRole("button", { name: "Thoughts" }));
  expect(screen.getByRole("heading", { name: "Thoughts" })).toBeInTheDocument();
  expect(screen.getAllByRole("main")).toHaveLength(1);

  fireEvent.click(within(bar).getByRole("button", { name: "More" }));
  expect(await screen.findByText("Natalia")).toBeInTheDocument();
  expect(within(bar).getByRole("button", { name: "More" })).toHaveAttribute("aria-current", "page");
});

it("returns to Reading when the club changes", async () => {
  const view = renderTabs(1);
  const bar = screen.getByRole("navigation");
  fireEvent.click(within(bar).getByRole("button", { name: "Shelf" }));
  expect(await screen.findByRole("heading", { name: "Your shelf" })).toBeInTheDocument();

  view.rerenderWithClub(2);
  expect(await screen.findByRole("heading", { name: "Reading" })).toBeInTheDocument();
  await waitFor(() =>
    expect(within(bar).getByRole("button", { name: "Reading" })).toHaveAttribute("aria-current", "page"),
  );
});
