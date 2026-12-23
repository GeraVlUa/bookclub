import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { Shelf } from "./Shelf";

// The network is faked at the API client: these tests are about what the shelf shows and sends.
const get = vi.hoisted(() => vi.fn());
const post = vi.hoisted(() => vi.fn());
const patch = vi.hoisted(() => vi.fn());
const del = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { get, post, patch, del } }));

const YEAR = new Date().getFullYear();

type ItemOverrides = {
  id?: number;
  title?: string;
  author?: string | null;
  pages?: number | null;
  has_cover?: boolean;
  status?: "read" | "reading" | "own";
  rating?: number | null;
  finished_on?: string | null;
  can_edit?: boolean;
};

function shelfItem(over: ItemOverrides = {}) {
  const {
    id = 5,
    title = "The Master and Margarita",
    author = "Mikhail Bulgakov",
    pages = 412,
    has_cover = false,
    status = "read",
    rating = 4,
    finished_on = `${YEAR}-10-12`,
    can_edit = true,
  } = over;
  return {
    book: { id, title, author, pages, has_cover },
    status,
    rating,
    finished_on,
    can_edit,
  };
}

function shelfPage(over: {
  items?: ReturnType<typeof shelfItem>[];
  total?: number;
  page?: number;
  page_size?: number;
  counts?: { read: number; reading: number; own: number };
  years?: number[];
} = {}) {
  const items = over.items ?? [shelfItem()];
  return {
    items,
    total: over.total ?? items.length,
    page: over.page ?? 1,
    page_size: over.page_size ?? 24,
    counts: over.counts ?? { read: 1, reading: 0, own: 0 },
    years: over.years ?? [YEAR],
  };
}

function shelfStats(over: {
  books_read?: number;
  pages_read?: number;
  discussions?: number;
  best_month?: number | null;
  best_month_count?: number;
} = {}) {
  const monthly = Array.from({ length: 12 }, () => 0);
  monthly[9] = over.books_read ?? 1;
  return {
    books_read: over.books_read ?? 1,
    pages_read: over.pages_read ?? 412,
    discussions: over.discussions ?? 3,
    monthly,
    best_month: over.best_month === undefined ? 10 : over.best_month,
    best_month_count: over.best_month_count ?? (over.books_read ?? 1),
  };
}

let listData = shelfPage();
let statsData = shelfStats();

function renderShelf(locale = "en") {
  const value: SessionValue = {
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
  return render(
    <L10nProvider locale={locale}>
      <SessionContext value={value}>
        <Shelf />
      </SessionContext>
    </L10nProvider>,
  );
}

function callsTo(path: string) {
  return get.mock.calls.filter(([called]) => called === path);
}

function listQuery() {
  return callsTo("/api/books").at(-1)![1].params.query;
}

function statsQuery() {
  return callsTo("/api/books/stats").at(-1)![1].params.query;
}

function serializedForm(call: unknown[]): FormData {
  const options = call[1] as { body: Record<string, unknown>; bodySerializer: (body: unknown) => FormData };
  return options.bodySerializer(options.body);
}

function pickFinishedToday(dialog: HTMLElement) {
  fireEvent.click(within(dialog).getByRole("button", { name: "Finished on" }));
  const dateDialog = screen.getByRole("dialog", { name: "Finished on" });
  fireEvent.click(within(dateDialog).getByRole("button", { name: "Today" }));
  expect(screen.queryByRole("dialog", { name: "Finished on" })).not.toBeInTheDocument();
}

beforeEach(() => {
  get.mockReset();
  post.mockReset();
  patch.mockReset();
  del.mockReset();
  listData = shelfPage();
  statsData = shelfStats();
  get.mockImplementation(async (path: string) =>
    path === "/api/books/stats"
      ? { data: statsData, response: { status: 200 } }
      : { data: listData, response: { status: 200 } },
  );
  post.mockResolvedValue({ data: shelfItem({ id: 12, title: "New Book" }), response: { status: 201 } });
  patch.mockResolvedValue({ data: shelfItem(), response: { status: 200 } });
  del.mockResolvedValue({ data: undefined, response: { status: 204, ok: true } });
  URL.createObjectURL = vi.fn(() => "blob:fake");
  URL.revokeObjectURL = vi.fn();
});

it("loads my shelf for the year, showing stats, counts, covers and the busiest month", async () => {
  listData = shelfPage({
    items: [
      shelfItem(),
      shelfItem({
        id: 6,
        title: "Dune",
        author: "Frank Herbert",
        pages: 688,
        status: "reading",
        rating: null,
        finished_on: null,
      }),
      shelfItem({ id: 7, title: "Solaris", author: "Stanisław Lem", status: "own", rating: null, finished_on: null }),
    ],
    counts: { read: 1, reading: 1, own: 1 },
  });
  statsData = shelfStats({ books_read: 1, pages_read: 412, discussions: 3 });

  renderShelf();

  expect(screen.getByRole("heading", { name: "Your shelf" })).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "Edit The Master and Margarita" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Edit Dune" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Edit Solaris" })).toBeInTheDocument();
  expect(screen.getByText("💋💋💋💋")).toBeInTheDocument();

  const query = listQuery();
  expect(query).toMatchObject({
    status: "read",
    from: `${YEAR}-01-01`,
    to: `${YEAR}-12-31`,
    page: 1,
  });
  expect(statsQuery()).toEqual({ from: `${YEAR}-01-01`, to: `${YEAR}-12-31` });

  expect(screen.getByRole("radio", { name: "Read 1" })).toBeChecked();
  expect(screen.getByRole("radio", { name: "Reading 1" })).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: "Just own 1" })).toBeInTheDocument();

  expect(await screen.findByText("Busiest month — October, 1 book")).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Books finished per month" })).toBeInTheDocument();
  expect(screen.getByText("412")).toBeInTheDocument();
  expect(screen.getByText("3")).toBeInTheDocument();
});

it("changes status, pages, and searches with a debounce, always returning to page one", async () => {
  listData = shelfPage({ total: 30, page_size: 24 });
  renderShelf();
  await screen.findByRole("button", { name: "Edit The Master and Margarita" });
  expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("radio", { name: /Reading/ }));
  await waitFor(() => expect(listQuery()).toMatchObject({ status: "reading", page: 1 }));

  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await waitFor(() => expect(listQuery()).toMatchObject({ status: "reading", page: 2 }));

  fireEvent.change(screen.getByPlaceholderText("Search books"), { target: { value: "Dune" } });
  await waitFor(() => expect(listQuery()).toMatchObject({ status: "reading", q: "Dune", page: 1 }));
});

it("switches to the list view, shows finished dates, and changes the year for both calls", async () => {
  listData = shelfPage({
    items: [
      shelfItem(),
      shelfItem({
        id: 6,
        title: "Dune",
        author: "Frank Herbert",
        status: "reading",
        rating: null,
        finished_on: null,
      }),
    ],
    counts: { read: 1, reading: 1, own: 0 },
    years: [YEAR, YEAR - 1],
  });
  renderShelf();
  await screen.findByRole("button", { name: "Edit The Master and Margarita" });

  fireEvent.click(screen.getByRole("radio", { name: "List" }));
  expect(screen.getByRole("heading", { name: "The Master and Margarita" })).toBeInTheDocument();
  expect(screen.getByText("Mikhail Bulgakov")).toBeInTheDocument();
  expect(screen.getByText("Read")).toBeInTheDocument();
  expect(screen.getByText(/Finished Oct 12, \d{4}/)).toBeInTheDocument();
  expect(screen.getByText("Reading")).toBeInTheDocument();
  expect(screen.getAllByRole("listitem")).toHaveLength(2);

  const select = screen.getByRole("combobox", { name: "Year" });
  fireEvent.change(select, { target: { value: String(YEAR - 1) } });
  await waitFor(() =>
    expect(listQuery()).toMatchObject({ from: `${YEAR - 1}-01-01`, to: `${YEAR - 1}-12-31`, page: 1 }),
  );
  expect(statsQuery()).toEqual({ from: `${YEAR - 1}-01-01`, to: `${YEAR - 1}-12-31` });
});

it("offers the current year plus years with finished books, even when the selected year has no data", async () => {
  listData = shelfPage({
    items: [],
    counts: { read: 0, reading: 0, own: 0 },
    years: [2023, 2021],
  });
  statsData = shelfStats({ books_read: 0, pages_read: 0, discussions: 0, best_month: null, best_month_count: 0 });
  renderShelf();

  const select = screen.getByRole("combobox", { name: "Year" }) as HTMLSelectElement;
  expect(select).toHaveValue(String(YEAR));
  await waitFor(() =>
    expect([...select.options].map((option) => Number(option.value))).toEqual([YEAR, 2023, 2021]),
  );
  expect(await screen.findByText(`No finished books in ${YEAR} yet.`)).toBeInTheDocument();

  fireEvent.change(select, { target: { value: "2023" } });
  await waitFor(() =>
    expect(listQuery()).toMatchObject({ from: "2023-01-01", to: "2023-12-31", page: 1 }),
  );
  expect(statsQuery()).toEqual({ from: "2023-01-01", to: "2023-12-31" });
});

it("shows the empty shelf and a distinct empty message for a search with no matches", async () => {
  listData = shelfPage({ items: [], counts: { read: 0, reading: 0, own: 0 } });
  statsData = shelfStats({ books_read: 0, pages_read: 0, discussions: 0, best_month: null, best_month_count: 0 });
  renderShelf();

  expect(await screen.findByRole("heading", { name: "Nothing here yet" })).toBeInTheDocument();
  expect(screen.getByText("Add a book you read, are reading or simply own.")).toBeInTheDocument();
  expect(screen.getByText(`No finished books in ${YEAR} yet.`)).toBeInTheDocument();

  fireEvent.change(screen.getByPlaceholderText("Search books"), { target: { value: "Dune" } });
  expect(await screen.findByText("No books match this search.", {}, { timeout: 1500 })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Nothing here yet" })).not.toBeInTheDocument();
});

it("explains a failed shelf load and retries", async () => {
  let fail = true;
  get.mockImplementation(async (path: string) => {
    if (path === "/api/books" && fail) throw new TypeError("Failed to fetch");
    return path === "/api/books/stats"
      ? { data: statsData, response: { status: 200 } }
      : { data: listData, response: { status: 200 } };
  });
  renderShelf();

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not load your shelf. Check your connection and try again.",
  );
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("button", { name: "Edit The Master and Margarita" })).toBeInTheDocument();
  expect(callsTo("/api/books")).toHaveLength(2);
});

it("explains a failed year in numbers and retries without losing the shelf", async () => {
  let fail = true;
  get.mockImplementation(async (path: string) => {
    if (path === "/api/books/stats" && fail) throw new TypeError("Failed to fetch");
    return path === "/api/books/stats"
      ? { data: statsData, response: { status: 200 } }
      : { data: listData, response: { status: 200 } };
  });
  renderShelf();

  expect(await screen.findByRole("alert")).toHaveTextContent("Could not load your year in numbers.");
  expect(screen.getByRole("button", { name: "Edit The Master and Margarita" })).toBeInTheDocument();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Busiest month — October, 1 book")).toBeInTheDocument();
});

it("adds a read book with a cover link, a rating and today's finished date", async () => {
  listData = shelfPage({ items: [], counts: { read: 0, reading: 0, own: 0 } });
  renderShelf();
  await screen.findByRole("heading", { name: "Nothing here yet" });
  fireEvent.click(screen.getByRole("button", { name: "Add a book" }));
  const dialog = screen.getByRole("dialog", { name: "Add a book" });
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();

  fireEvent.change(within(dialog).getByPlaceholderText("Book title"), { target: { value: "  New Book  " } });
  fireEvent.change(within(dialog).getByPlaceholderText("Author"), { target: { value: " Jane Doe " } });
  fireEvent.change(within(dialog).getByPlaceholderText("Pages"), { target: { value: "300" } });
  fireEvent.change(within(dialog).getByPlaceholderText("https://"), {
    target: { value: "https://example.test/cover.jpg" },
  });
  fireEvent.click(within(dialog).getByRole("radio", { name: "Read" }));
  fireEvent.click(within(dialog).getByRole("button", { name: "4 of 5 kisses" }));
  pickFinishedToday(dialog);
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeEnabled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));

  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  const call = post.mock.calls.find(([path]) => path === "/api/books")!;
  const form = serializedForm(call);
  expect(form.get("title")).toBe("New Book");
  expect(form.get("author")).toBe("Jane Doe");
  expect(form.get("pages")).toBe("300");
  expect(form.get("status")).toBe("read");
  expect(form.get("rating")).toBe("4");
  expect(form.get("finished_on")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  expect(form.get("cover_url")).toBe("https://example.test/cover.jpg");
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Add a book" })).not.toBeInTheDocument());
});

it("refuses an invalid page count in the editor", async () => {
  listData = shelfPage({ items: [], counts: { read: 0, reading: 0, own: 0 } });
  renderShelf();
  fireEvent.click(await screen.findByRole("button", { name: "Add a book" }));
  const dialog = screen.getByRole("dialog", { name: "Add a book" });
  fireEvent.change(within(dialog).getByPlaceholderText("Book title"), { target: { value: "New Book" } });
  fireEvent.change(within(dialog).getByPlaceholderText("Pages"), { target: { value: "0" } });
  expect(within(dialog).getByText("The page count must be a whole number, 1 or more.")).toBeInTheDocument();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.change(within(dialog).getByPlaceholderText("Pages"), { target: { value: "120" } });
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeEnabled();
});

it("edits a shelf entry and sends explicit clear flags for emptied fields", async () => {
  renderShelf();
  fireEvent.click(await screen.findByRole("button", { name: "Edit The Master and Margarita" }));
  const dialog = screen.getByRole("dialog", { name: "Edit book" });
  expect(within(dialog).getByPlaceholderText("Book title")).toHaveValue("The Master and Margarita");
  expect(within(dialog).getByPlaceholderText("Author")).toHaveValue("Mikhail Bulgakov");
  expect(within(dialog).getByPlaceholderText("Pages")).toHaveValue(412);
  expect(within(dialog).getByRole("radio", { name: "Read" })).toBeChecked();
  expect(within(dialog).getByRole("button", { name: "4 of 5 kisses" })).toHaveAttribute("aria-pressed", "true");

  fireEvent.change(within(dialog).getByPlaceholderText("Author"), { target: { value: "   " } });
  fireEvent.change(within(dialog).getByPlaceholderText("Pages"), { target: { value: "" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "No rating" }));
  fireEvent.click(within(dialog).getByRole("button", { name: "Finished on" }));
  fireEvent.click(within(screen.getByRole("dialog", { name: "Finished on" })).getByRole("button", { name: "Clear" }));
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));

  await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
  const call = patch.mock.calls[0];
  expect(call[0]).toBe("/api/books/{book_id}");
  expect(call[1].params).toEqual({ path: { book_id: 5 } });
  expect(call[1].body).toMatchObject({
    title: "The Master and Margarita",
    status: "read",
    clear_author: true,
    clear_pages: true,
    clear_rating: true,
    clear_finished_on: true,
  });
  expect(call[1].body).not.toHaveProperty("author");
  expect(call[1].body).not.toHaveProperty("pages");
  expect(call[1].body).not.toHaveProperty("rating");
  expect(call[1].body).not.toHaveProperty("finished_on");
  const form = serializedForm(call);
  expect(form.get("clear_author")).toBe("true");
  expect(form.get("clear_pages")).toBe("true");
  expect(form.get("clear_rating")).toBe("true");
  expect(form.get("clear_finished_on")).toBe("true");
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Edit book" })).not.toBeInTheDocument());
});

it("keeps book details read-only when a club reading owns them, but still changes shelf fields", async () => {
  listData = shelfPage({
    items: [shelfItem({ can_edit: false, status: "reading", rating: null, finished_on: null })],
    counts: { read: 0, reading: 1, own: 0 },
  });
  renderShelf();
  fireEvent.click(await screen.findByRole("button", { name: "Edit The Master and Margarita" }));
  const dialog = screen.getByRole("dialog", { name: "Edit book" });
  expect(within(dialog).queryByPlaceholderText("Book title")).not.toBeInTheDocument();
  expect(within(dialog).getByText(/belongs to a club reading/i)).toBeInTheDocument();

  fireEvent.click(within(dialog).getByRole("radio", { name: "Just own" }));
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
  const call = patch.mock.calls[0];
  expect(call[1].body).toEqual({
    status: "own",
    clear_author: false,
    clear_pages: false,
    clear_rating: false,
    clear_finished_on: false,
  });
  expect(serializedForm(call).get("status")).toBe("own");
});

it("removes a shelf entry after confirming and reloads", async () => {
  renderShelf();
  fireEvent.click(await screen.findByRole("button", { name: "Edit The Master and Margarita" }));
  const dialog = screen.getByRole("dialog", { name: "Edit book" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Remove from shelf" }));

  await waitFor(() => expect(del).toHaveBeenCalledTimes(1));
  expect(del.mock.calls[0][0]).toBe("/api/books/{book_id}");
  expect(del.mock.calls[0][1].params).toEqual({ path: { book_id: 5 } });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  await waitFor(() => expect(callsTo("/api/books").length).toBeGreaterThanOrEqual(2));
});

it("maps a refused add to a message in the club's language, never English server detail", async () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  post.mockResolvedValueOnce({
    error: { detail: [{ msg: "Input should be less than or equal to 9999" }] },
    response: { status: 422 },
  });
  listData = shelfPage({ items: [], counts: { read: 0, reading: 0, own: 0 } });
  renderShelf();
  fireEvent.click(await screen.findByRole("button", { name: "Add a book" }));
  const dialog = screen.getByRole("dialog", { name: "Add a book" });
  fireEvent.change(within(dialog).getByPlaceholderText("Book title"), { target: { value: "New Book" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));

  expect(await within(dialog).findByRole("alert")).toHaveTextContent("Check the form and try again.");
  expect(within(dialog).getByRole("alert")).not.toHaveTextContent("less than or equal");
  expect(warn).toHaveBeenCalledWith(expect.stringContaining("less than or equal to 9999"));
  warn.mockRestore();
});

it("closes the editor on Escape and on its close button", async () => {
  renderShelf();
  fireEvent.click(await screen.findByRole("button", { name: "Add a book" }));
  let dialog = screen.getByRole("dialog", { name: "Add a book" });
  fireEvent.keyDown(dialog, { key: "Escape" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Add a book" }));
  dialog = screen.getByRole("dialog", { name: "Add a book" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("speaks Ukrainian in the Ukrainian club", async () => {
  renderShelf("ua");
  expect(screen.getByRole("heading", { name: "Твоя полиця" })).toBeInTheDocument();
  expect(await screen.findByRole("radio", { name: /Прочитано 1/ })).toBeChecked();
  expect(screen.getByRole("radio", { name: /Читаю 0/ })).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: /Є просто 0/ })).toBeInTheDocument();
  expect(await screen.findByText(/Найактивніший місяць — жовтень, 1 книжка/)).toBeInTheDocument();
});
