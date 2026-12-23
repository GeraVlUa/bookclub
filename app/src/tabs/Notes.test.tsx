import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { Notes } from "./Notes";

const get = vi.hoisted(() => vi.fn());
const post = vi.hoisted(() => vi.fn());
const patch = vi.hoisted(() => vi.fn());
const del = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { get, post, patch, del } }));

type Note = {
  id: number;
  author: { id: number; display_name: string; photo_url: string | null };
  anchor: {
    unit: "page" | "percent";
    value: string;
    pct: string;
    page: number | null;
  };
  body: string;
  is_private: boolean;
  is_mine: boolean;
  created_at: string;
  updated_at: string;
};

function book(id: number, title: string, over: Record<string, unknown> = {}) {
  return { id, title, author: "Author", pages: 400, has_cover: false, ...over };
}

function reading(id: number, bookId: number, over: Record<string, unknown> = {}) {
  return {
    id,
    book_id: bookId,
    group_label: null,
    starts_on: "2027-01-06",
    ends_on: "2027-02-03",
    discussion_at: null,
    status: "active",
    announced: true,
    ...over,
  };
}

function note(over: Partial<Note> = {}): Note {
  const id = over.id ?? 1;
  return {
    id,
    author: { id: 14, display_name: "Наталя", photo_url: null },
    anchor: { unit: "page", value: "100.00", pct: "25.00", page: 100 },
    body: "a thought",
    is_private: false,
    is_mine: true,
    created_at: "2027-01-10T10:00:00Z",
    updated_at: "2027-01-10T10:00:00Z",
    ...over,
  };
}

type Contexts = {
  current: { reading: ReturnType<typeof reading>; book: ReturnType<typeof book> }[];
  shelf: { book: ReturnType<typeof book>; status: "read" | "reading" | "own" }[];
  history: { reading: ReturnType<typeof reading>; book: ReturnType<typeof book> }[];
};

function emptyContexts(): Contexts {
  return { current: [], shelf: [], history: [] };
}

function renderNotes(locale = "en") {
  const value: SessionValue = {
    status: "ready",
    user: { id: 14, first_name: "Наталя", display_name: "Наталя", username: null, photo_url: null },
    club: { id: 1, title: "Gossip Club", locale, timezone: "Europe/Kyiv", tg_chat_id: null },
    isAdmin: false,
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
      <SessionContext value={value}>
        <Notes />
      </SessionContext>
    </L10nProvider>,
  );
}

let contexts: Contexts;
let notes: Record<number, { mine: Note[]; all: Note[] }>;
let locked: Record<
  number,
  {
    count: number;
    from_pct: string | null;
    to_pct: string | null;
    from_page: number | null;
    to_page: number | null;
  }
>;

function notesCalls(bookId: number, scope: "mine" | "all") {
  return get.mock.calls.filter(
    ([path, options]) =>
      path === "/api/books/{book_id}/notes" &&
      options?.params?.path?.book_id === bookId &&
      options?.params?.query?.scope === scope,
  );
}

function postCalls(bookId = 5) {
  return post.mock.calls.filter(
    ([path, options]) =>
      path === "/api/books/{book_id}/notes" &&
      options?.params?.path?.book_id === bookId,
  );
}

beforeEach(() => {
  get.mockReset();
  post.mockReset();
  patch.mockReset();
  del.mockReset();
  contexts = emptyContexts();
  notes = {};
  locked = {};
  get.mockImplementation(async (path: string, options?: any) => {
    if (path === "/api/notes/contexts") {
      return { data: contexts, response: { status: 200 } };
    }
    if (path === "/api/books/{book_id}/notes") {
      const bookId = options.params.path.book_id as number;
      const scope = options.params.query.scope as "mine" | "all";
      return {
        data: { items: notes[bookId]?.[scope] ?? [] },
        response: { status: 200 },
      };
    }
    if (path === "/api/books/{book_id}/notes/locked") {
      const bookId = options.params.path.book_id;
      return {
        data:
          locked[bookId] ?? {
            count: 0,
            from_pct: null,
            to_pct: null,
            from_page: null,
            to_page: null,
          },
        response: { status: 200 },
      };
    }
    return { data: new Blob(["x"]), response: { status: 200 } };
  });
});

it("opens the first current joined reading with only mine by default", async () => {
  const currentBook = book(5, "Двір розколотої гармонії");
  contexts.current = [{ reading: reading(9, 5), book: currentBook }];
  contexts.shelf = [{ book: book(6, "Shelf book"), status: "own" }];
  notes[5] = {
    mine: [
      note({ id: 1, body: "my public thought" }),
      note({ id: 2, body: "my private thought", is_private: true }),
    ],
    all: [
      note({
        id: 3,
        body: "her public thought",
        is_mine: false,
        author: { id: 15, display_name: "Оля", photo_url: null },
      }),
    ],
  };

  renderNotes();

  expect(await screen.findByRole("heading", { name: "Thoughts" })).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "Change book" })).toHaveTextContent(
    "Двір розколотої гармонії",
  );
  expect(await screen.findByText("my public thought")).toBeInTheDocument();
  expect(screen.getByText("my private thought")).toBeInTheDocument();
  expect(screen.getByText("only for you 🔒")).toBeInTheDocument();
  expect(screen.queryByText("her public thought")).not.toBeInTheDocument();
  expect(screen.getAllByText("You")).toHaveLength(2);

  expect(notesCalls(5, "mine")).toHaveLength(1);
  expect(notesCalls(5, "all")).toHaveLength(0);
  expect(screen.getByRole("radio", { name: "Only mine" })).toBeChecked();
  expect(screen.getByRole("radio", { name: "All thoughts" })).not.toBeChecked();
  expect(get).toHaveBeenCalledWith("/api/books/{book_id}/notes/locked", {
    params: { path: { book_id: 5 } },
  });
});

it("shows everyone's reached thoughts and the locked spoiler count in all scope", async () => {
  contexts.current = [{ reading: reading(9, 5), book: book(5, "Двір") }];
  notes[5] = {
    mine: [note({ id: 1, body: "my thought" })],
    all: [
      note({ id: 1, body: "my thought" }),
      note({
        id: 2,
        body: "her reached thought",
        is_mine: false,
        author: { id: 15, display_name: "Оля", photo_url: null },
      }),
    ],
  };
  locked[5] = {
    count: 3,
    from_pct: "30.00",
    to_pct: "75.00",
    from_page: 120,
    to_page: 300,
  };

  renderNotes();
  expect(await screen.findByText("my thought")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: "All thoughts" }));

  expect(await screen.findByText("her reached thought")).toBeInTheDocument();
  expect(notesCalls(5, "all")).toHaveLength(1);
  expect(screen.getByText("Spoilers ahead 🙈")).toBeInTheDocument();
  expect(
    screen.getByText("3 thoughts from pages 120–300 will open when you read that far"),
  ).toBeInTheDocument();
});

it("speaks Ukrainian for the scope tabs and the locked plural", async () => {
  contexts.current = [{ reading: reading(9, 5), book: book(5, "Двір") }];
  notes[5] = { mine: [note({ body: "моя думка", is_private: true })], all: [] };
  locked[5] = {
    count: 3,
    from_pct: "30.00",
    to_pct: "75.00",
    from_page: 120,
    to_page: 300,
  };

  renderNotes("ua");

  expect(await screen.findByText("моя думка")).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: "Тільки мої" })).toBeChecked();
  expect(screen.getByRole("radio", { name: "Усі думки" })).toBeInTheDocument();
  expect(screen.getByText("Далі — спойлери 🙈")).toBeInTheDocument();
  expect(
    screen.getByText("3 думки зі сторінок 120–300 відкриються, коли ти до них дочитаєш"),
  ).toBeInTheDocument();
  expect(screen.getByText("лише для тебе 🔒")).toBeInTheDocument();
});

it("falls back to a shelf book when there is no current reading and switches books", async () => {
  contexts.current = [{ reading: reading(9, 5), book: book(5, "Current book") }];
  contexts.shelf = [
    { book: book(6, "Shelf book"), status: "own" },
    { book: book(5, "Current book"), status: "reading" },
  ];
  notes[5] = { mine: [note({ id: 1, body: "current thought" })], all: [] };
  notes[6] = { mine: [note({ id: 2, body: "shelf thought" })], all: [] };

  renderNotes();
  expect(await screen.findByText("current thought")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Change book" }));

  const dialog = screen.getByRole("dialog", { name: "Choose a book" });
  expect(within(dialog).getByText("Reading now")).toBeInTheDocument();
  expect(within(dialog).getByText("On your shelf")).toBeInTheDocument();
  // The shelf duplicates the current book; the picker shows it once under readings.
  expect(within(dialog).getAllByRole("button", { name: /Current book/ })).toHaveLength(1);
  fireEvent.click(within(dialog).getByRole("button", { name: /Shelf book/ }));

  expect(await screen.findByText("shelf thought")).toBeInTheDocument();
  expect(notesCalls(6, "mine")).toHaveLength(1);
});

it("selects the first shelf book by default when there are no current readings", async () => {
  contexts.shelf = [{ book: book(6, "Shelf book"), status: "reading" }];
  notes[6] = { mine: [note({ id: 2, body: "shelf thought" })], all: [] };

  renderNotes();
  expect(await screen.findByText("shelf thought")).toBeInTheDocument();
  expect(notesCalls(6, "mine")).toHaveLength(1);
});

it("walks history of finished readings with thoughts and can come back", async () => {
  contexts.history = [
    { reading: reading(11, 7, { status: "finished" }), book: book(7, "Finished book") },
    { reading: reading(12, 8, { status: "finished" }), book: book(8, "Another finished") },
  ];
  notes[7] = { mine: [note({ id: 1, body: "finished thought" })], all: [] };

  renderNotes();

  expect(await screen.findByRole("heading", { name: "No thoughts yet" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Add a thought" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Past readings" }));

  expect(screen.getByRole("heading", { name: "Past readings" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Add a thought" })).not.toBeInTheDocument();
  const finished = screen.getByRole("button", { name: /Finished book/ });
  expect(within(finished).getByText(/Finished Feb 3, 2027/)).toBeInTheDocument();
  fireEvent.click(finished);

  expect(await screen.findByRole("heading", { name: "Thoughts" })).toBeInTheDocument();
  expect(await screen.findByText("finished thought")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Back" }));

  expect(screen.getByRole("heading", { name: "Past readings" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Back" }));
  expect(screen.getByRole("heading", { name: "Thoughts" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "No thoughts yet" })).toBeInTheDocument();
});

it("adds a thought with its page anchor and privacy, then reloads", async () => {
  contexts.current = [{ reading: reading(9, 5), book: book(5, "Двір") }];
  notes[5] = { mine: [], all: [] };
  const created = note({
    id: 20,
    body: "Lovely scene",
    is_private: true,
    anchor: { unit: "page", value: "213.00", pct: "53.25", page: 213 },
  });
  post.mockImplementation(async () => {
    notes[5].mine = [created];
    return { data: created, response: { status: 201 } };
  });

  renderNotes();
  expect(await screen.findByText("No thoughts here yet.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Add a thought" }));

  const dialog = screen.getByRole("dialog", { name: "New thought" });
  expect(within(dialog).getByRole("radio", { name: "Page" })).toBeChecked();
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Page" }), { target: { value: "213" } });
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Thought" }), {
    target: { value: "  Lovely scene  " },
  });
  fireEvent.click(within(dialog).getByRole("checkbox", { name: /Only for me/ }));
  fireEvent.click(within(dialog).getByRole("button", { name: "Save thought" }));

  await waitFor(() => expect(postCalls(5)).toHaveLength(1));
  expect(postCalls(5)[0][1].body).toEqual({
    unit: "page",
    value: "213",
    body: "Lovely scene",
    is_private: true,
  });
  expect(await screen.findByText("Lovely scene")).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByText("p. 213")).toBeInTheDocument();
  expect(screen.getByText("only for you 🔒")).toBeInTheDocument();
});

it("defaults to percent on a book without pages and refuses a page anchor", async () => {
  contexts.shelf = [
    { book: book(6, "Audio book", { pages: null }), status: "own" },
  ];
  notes[6] = { mine: [], all: [] };
  const created = note({
    id: 25,
    body: "at the climax",
    anchor: { unit: "percent", value: "66.66", pct: "66.66", page: null },
  });
  post.mockImplementation(async () => {
    notes[6].mine = [created];
    return { data: created, response: { status: 201 } };
  });

  renderNotes();
  await screen.findByText("No thoughts here yet.");
  fireEvent.click(screen.getByRole("button", { name: "Add a thought" }));
  const dialog = screen.getByRole("dialog", { name: "New thought" });
  expect(within(dialog).getByRole("radio", { name: "Page" })).toBeDisabled();
  expect(within(dialog).getByRole("radio", { name: "Percent" })).toBeChecked();
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Percent" }), {
    target: { value: "66.66" },
  });
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Thought" }), {
    target: { value: "at the climax" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save thought" }));

  await waitFor(() => expect(postCalls(6)).toHaveLength(1));
  expect(postCalls(6)[0][1].body.unit).toBe("percent");
  expect(postCalls(6)[0][1].body.value).toBe("66.66");
  expect(postCalls(6)[0][1].body.is_private).toBe(false);
  expect(await screen.findByText("66.66%")).toBeInTheDocument();
});

it("validates fields before sending and reports a server refusal in place", async () => {
  contexts.current = [{ reading: reading(9, 5), book: book(5, "Двір") }];
  notes[5] = { mine: [], all: [] };

  renderNotes();
  await screen.findByText("No thoughts here yet.");
  fireEvent.click(screen.getByRole("button", { name: "Add a thought" }));
  const dialog = screen.getByRole("dialog", { name: "New thought" });
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Page" }), { target: { value: "500" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save thought" }));
  expect(
    within(dialog).getByText("Enter a whole page from 1 to 400."),
  ).toBeInTheDocument();
  expect(within(dialog).getByText("Write a thought first.")).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();

  fireEvent.change(within(dialog).getByRole("textbox", { name: "Page" }), { target: { value: "20" } });
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Thought" }), {
    target: { value: "valid body" },
  });
  post.mockResolvedValue({
    data: undefined,
    error: { detail: "some refusal" },
    response: { status: 404 },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save thought" }));
  expect(
    await within(dialog).findByText("This book or thought is no longer available."),
  ).toBeInTheDocument();
  expect(dialog).toBeInTheDocument();
});

it("edits a thought, sending the anchor only when it moved", async () => {
  contexts.current = [{ reading: reading(9, 5), book: book(5, "Двір") }];
  const original = note({ id: 7, body: "old body" });
  notes[5] = { mine: [original], all: [] };
  patch.mockImplementation(async (_path: string, options: any) => {
    const current = notes[5].mine[0];
    const body = options.body;
    const updated: Note = {
      ...current,
      body: body.body ?? current.body,
      is_private: body.is_private ?? current.is_private,
      anchor: body.unit
        ? {
            unit: body.unit,
            value: body.unit === "page" ? `${body.value}.00` : `${body.value}`,
            pct: body.unit === "page" ? "30.00" : String(body.value),
            page: body.unit === "page" ? Number(body.value) : null,
          }
        : current.anchor,
      updated_at: "2027-01-10T11:00:00Z",
    };
    notes[5].mine = [updated];
    return { data: updated, response: { status: 200 } };
  });

  renderNotes();
  await screen.findByText("old body");
  fireEvent.click(screen.getByRole("button", { name: "Edit the thought" }));
  let dialog = screen.getByRole("dialog", { name: "Edit thought" });
  expect(within(dialog).getByRole("textbox", { name: "Page" })).toHaveValue("100");
  expect(within(dialog).getByRole("textbox", { name: "Thought" })).toHaveValue("old body");
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Page" }), { target: { value: "120" } });
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Thought" }), {
    target: { value: "new body" },
  });
  fireEvent.click(within(dialog).getByRole("checkbox", { name: /Only for me/ }));
  fireEvent.click(within(dialog).getByRole("button", { name: "Save thought" }));

  await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
  expect(patch.mock.calls[0][0]).toBe("/api/notes/{note_id}");
  expect(patch.mock.calls[0][1].params).toEqual({ path: { note_id: 7 } });
  expect(patch.mock.calls[0][1].body).toEqual({
    body: "new body",
    is_private: true,
    unit: "page",
    value: "120",
  });
  expect(await screen.findByText("new body")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Edit the thought" }));
  dialog = screen.getByRole("dialog", { name: "Edit thought" });
  expect(within(dialog).getByRole("textbox", { name: "Page" })).toHaveValue("120");
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Thought" }), {
    target: { value: "only text changed" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save thought" }));
  await waitFor(() => expect(patch).toHaveBeenCalledTimes(2));
  expect(patch.mock.calls[1][1].body).toEqual({
    body: "only text changed",
    is_private: true,
  });
});

it("deletes a thought only after confirmation", async () => {
  contexts.current = [{ reading: reading(9, 5), book: book(5, "Двір") }];
  notes[5] = { mine: [note({ id: 7, body: "delete me" })], all: [] };
  del.mockImplementation(async () => {
    notes[5].mine = [];
    return { response: { ok: true, status: 204 } };
  });

  renderNotes();
  await screen.findByText("delete me");
  fireEvent.click(screen.getByRole("button", { name: "Delete the thought" }));
  let dialog = screen.getByRole("dialog", { name: "Delete this thought?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Keep it" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(del).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Delete the thought" }));
  dialog = screen.getByRole("dialog", { name: "Delete this thought?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(del).toHaveBeenCalledTimes(1));
  expect(del.mock.calls[0][0]).toBe("/api/notes/{note_id}");
  expect(del.mock.calls[0][1].params).toEqual({ path: { note_id: 7 } });
  expect(await screen.findByText("No thoughts here yet.")).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("shows retry on load failures and recovers", async () => {
  contexts.current = [{ reading: reading(9, 5), book: book(5, "Двір") }];
  notes[5] = { mine: [note({ body: "after retry" })], all: [] };
  get.mockImplementation(async (path: string, options?: any) => {
    if (path === "/api/notes/contexts") {
      if (get.mock.calls.filter(([p]) => p === "/api/notes/contexts").length === 1) {
        throw new TypeError("Failed to fetch");
      }
      return { data: contexts, response: { status: 200 } };
    }
    if (path === "/api/books/{book_id}/notes") {
      return {
        data: { items: notes[options.params.path.book_id]?.mine ?? [] },
        response: { status: 200 },
      };
    }
    return {
      data: { count: 0, from_pct: null, to_pct: null, from_page: null, to_page: null },
      response: { status: 200 },
    };
  });

  renderNotes();
  expect(await screen.findByText(/Could not load thoughts/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("after retry")).toBeInTheDocument();
});
