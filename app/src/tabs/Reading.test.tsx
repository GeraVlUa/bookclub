import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import theme from "../ui/theme.css?raw";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { Reading } from "./Reading";

// The network is faked at the API client: these tests are about what the screen shows and sends.
const get = vi.hoisted(() => vi.fn());
const post = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { get, post } }));

const impactOccurred = vi.fn();

type Row = { id: number; first_name: string; pct: string | null; page?: number | null };

function book(over: Record<string, unknown> = {}) {
  return { id: 5, title: "Двір розколотої гармонії", author: "Сара Дж. Маас", pages: 368, has_cover: false, ...over };
}

function reading(
  over: {
    id?: number;
    book?: Record<string, unknown>;
    joined?: boolean;
    mine?: { pct: string; page: number | null } | null;
    pace?: string | null;
    others?: Row[];
    group?: string | null;
    discussion?: string | null;
    status?: string;
  } = {},
) {
  const id = over.id ?? 9;
  return {
    reading: {
      id,
      book_id: over.book?.id ?? 5,
      group_label: over.group ?? null,
      starts_on: "2027-01-06",
      ends_on: "2027-02-03",
      discussion_at: over.discussion ?? null,
      status: over.status ?? "active",
      announced: true,
    },
    book: book(over.book),
    my_progress: over.mine === undefined ? { pct: "57.88", page: 213 } : over.mine,
    others: (over.others ?? []).map((o) => ({
      id: o.id,
      first_name: o.first_name,
      username: null,
      photo_url: null,
      progress: o.pct === null ? null : { pct: o.pct, page: o.page ?? null },
    })),
    pace_pct: over.pace === undefined ? "66.00" : over.pace,
    joined: over.joined ?? true,
  };
}

const state: { home: { readings: ReturnType<typeof reading>[] } } = { home: { readings: [] } };
const homeCalls = () => get.mock.calls.filter(([path]) => path === "/api/home").length;

function renderReading(readings: ReturnType<typeof reading>[], locale = "en") {
  state.home = { readings };
  const value: SessionValue = {
    status: "ready",
    user: { id: 7, first_name: "Наталя", display_name: "Наталя", username: null, photo_url: null },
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
        <Reading />
      </SessionContext>
    </L10nProvider>,
  );
}

const CLUB = [
  { id: 1, first_name: "Катя", pct: "100.00", page: 368 },
  { id: 2, first_name: "Софія", pct: "89.40", page: 329 },
  { id: 3, first_name: "Юля", pct: "34.00", page: 125 },
];

beforeEach(() => {
  get.mockReset();
  post.mockReset();
  impactOccurred.mockReset();
  (window as any).Telegram = { WebApp: { HapticFeedback: { impactOccurred } } };
  get.mockImplementation(async (path: string) =>
    path === "/api/home"
      ? { data: state.home, response: { status: 200 } }
      : { data: new Blob(["x"], { type: "image/jpeg" }), response: { status: 200 } },
  );
  post.mockResolvedValue({ data: { pct: "60.00", page: 220 }, response: { status: 201 } });
  URL.createObjectURL = vi.fn(() => "blob:fake");
  URL.revokeObjectURL = vi.fn();
});

it("shows my page and everyone else's", async () => {
  renderReading([reading({ others: CLUB })]);
  expect(await screen.findByRole("heading", { name: "Двір розколотої гармонії" })).toBeInTheDocument();
  expect(screen.getByText("Сара Дж. Маас")).toBeInTheDocument();
  expect(screen.getByText("page 213 of 368")).toBeInTheDocument();
  expect(screen.getByTestId("my-pct")).toHaveTextContent("58%"); // 57.88 rounds, as the mockup shows
  const rows = screen.getAllByRole("listitem");
  expect(rows.map((r) => r.textContent)).toEqual([
    expect.stringContaining("Катя"),
    expect.stringContaining("Софія"),
    expect.stringContaining("You"),
    expect.stringContaining("Юля"),
  ]);
  expect(within(rows[1]).getByText("89%")).toBeInTheDocument();
  expect(within(rows[2]).getByText("58%")).toBeInTheDocument();
  expect(screen.getByText("club at 66%")).toBeInTheDocument();
  expect(screen.getByTestId("pace-tick")).toHaveStyle({ left: "66%" });
});

it("shows a kiss for someone who has finished, not a percentage", async () => {
  renderReading([reading({ others: CLUB })]);
  const row = (await screen.findAllByRole("listitem"))[0];
  expect(within(row).getByText("Катя")).toBeInTheDocument();
  expect(within(row).getByText("💋")).toBeInTheDocument();
  expect(within(row).queryByText(/100/)).not.toBeInTheDocument();
});

it("shows a kiss in place of my own percentage once I have finished", async () => {
  renderReading([reading({ mine: { pct: "100.00", page: 368 }, others: CLUB })]);
  const mine = (await screen.findAllByRole("listitem")).find((r) => r.textContent?.includes("You"))!;
  expect(within(mine).getByText("💋")).toBeInTheDocument();
  expect(screen.getByTestId("my-pct")).toHaveTextContent("💋");
  expect(screen.queryByText("100%")).not.toBeInTheDocument();
});

it("stacks a second parallel reading below the first", async () => {
  renderReading([
    reading({ others: CLUB }),
    reading({ id: 10, book: { id: 6, title: "Вчорашня", author: "Автор Б" }, group: "фентезі", joined: false, pace: null }),
  ]);
  const first = await screen.findByRole("heading", { name: "Двір розколотої гармонії" });
  const second = screen.getByRole("heading", { name: "Вчорашня" }); // the cover repeats the title
  expect(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByText('group "фентезі"')).toBeInTheDocument();
  expect(screen.getAllByRole("article")).toHaveLength(2);
});

it("never lets a nearly finished book read as 100%", async () => {
  renderReading([reading({ mine: { pct: "99.60", page: 367 } })]);
  expect(await screen.findByTestId("my-pct")).toHaveTextContent("99%");
});

it("does not announce a planned reading as being read now", async () => {
  renderReading([reading({ status: "planned" })]);
  expect(await screen.findByText("starts Jan 6")).toBeInTheDocument();
  expect(screen.queryByText("reading together now")).not.toBeInTheDocument();
  // The server takes pages on a planned reading (early starters), so the button stays.
  expect(screen.getByRole("button", { name: /I'm on page/ })).toBeInTheDocument();
});

it("says «починаємо» in Ukrainian for a planned reading", async () => {
  renderReading([reading({ status: "planned" })], "ua");
  expect(await screen.findByText(/^починаємо /)).toBeInTheDocument();
  expect(screen.queryByText("зараз читаємо разом")).not.toBeInTheDocument();
});

it("shows her own row when she is the only one who has joined", async () => {
  renderReading([reading({ others: [] })]);
  const rows = await screen.findAllByRole("listitem");
  expect(rows).toHaveLength(1);
  expect(rows[0]).toHaveTextContent("You");
  expect(rows[0]).toHaveTextContent("58%");
  expect(screen.getByText("1 reader")).toBeInTheDocument();
});

it("gives her own avatar a letter, like everyone else's", async () => {
  renderReading([reading({ others: CLUB })], "ua");
  const mine = (await screen.findAllByRole("listitem")).find((r) => r.textContent?.includes("Ти"))!;
  expect(mine).toHaveTextContent("Я");
});

it("keeps the list and says so quietly when a refresh fails after a save", async () => {
  renderReading([reading()]);
  fireEvent.click(await screen.findByRole("button", { name: /I'm on page/ }));
  get.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  fireEvent.click(screen.getByRole("button", { name: /^223$/ }));
  expect(await screen.findByRole("status")).toHaveTextContent("Could not refresh");
  expect(screen.getByRole("heading", { name: "Двір розколотої гармонії" })).toBeInTheDocument();
  expect(screen.queryByText(/Could not load/)).not.toBeInTheDocument();
});

it("moves focus onto the sheet itself when it opens, not into the field, and Escape closes it", async () => {
  renderReading([reading()]);
  fireEvent.click(await screen.findByRole("button", { name: /I'm on page/ }));
  const sheet = screen.getByRole("dialog");
  // On iOS a focused field opens the keyboard at once, and the keyboard covers the fixed sheet,
  // chips included: so the field must wait for her tap.
  expect(sheet).toHaveFocus();
  expect(screen.getByLabelText("Page")).not.toHaveFocus();
  expect(screen.getAllByRole("button", { name: /^\d+$/ }).length).toBeGreaterThan(0); // the chips are there
  fireEvent.keyDown(sheet, { key: "Escape" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("puts the reading she is in above one she has not joined, whatever order the server sent", async () => {
  renderReading([
    reading({ id: 10, book: { id: 6, title: "Вчорашня" }, joined: false, pace: null }),
    reading({ id: 9 }),
  ]);
  const cards = await screen.findAllByRole("article");
  expect(cards[0]).toHaveTextContent("Двір розколотої гармонії");
  expect(cards[1]).toHaveTextContent("Вчорашня");
});

it("offers Join when I have not joined, and shows no pace to someone outside the group", async () => {
  // pace_pct is set on purpose: the server withholds it, and if it ever did not, the screen must
  // not become the leak. Joined, the same data draws the tick (the first test above).
  renderReading([reading({ joined: false, mine: null, pace: "66.00", others: CLUB })]);
  expect(await screen.findByRole("button", { name: "Join" })).toBeInTheDocument();
  expect(screen.getByText("You have not joined")).toBeInTheDocument();
  expect(screen.queryByTestId("pace-tick")).not.toBeInTheDocument();
  expect(screen.queryByText(/club at/)).not.toBeInTheDocument();
  expect(screen.queryByText("Катя")).not.toBeInTheDocument(); // nor the group's people
  expect(screen.queryByRole("button", { name: /I'm on page/ })).not.toBeInTheDocument();
});

it("joins, then shows the reading as hers", async () => {
  renderReading([reading({ joined: false, mine: null, pace: null })]);
  post.mockImplementationOnce(async () => {
    state.home = { readings: [reading({ mine: null, pace: "0.00" })] };
    return { data: { id: 1 }, response: { status: 201 } };
  });
  fireEvent.click(await screen.findByRole("button", { name: "Join" }));
  expect(await screen.findByRole("button", { name: /I'm on page/ })).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith("/api/readings/{reading_id}/join", { params: { path: { reading_id: 9 } } });
  expect(screen.queryByRole("button", { name: "Join" })).not.toBeInTheDocument();
});

it("records progress in two taps and fires haptic feedback", async () => {
  renderReading([reading({ others: CLUB })], "ua");
  fireEvent.click(await screen.findByRole("button", { name: /сторінці/i }));
  fireEvent.click(screen.getByRole("button", { name: /^223$/ })); // 213 + 10
  await waitFor(() =>
    expect(post).toHaveBeenCalledWith("/api/readings/{reading_id}/progress", {
      params: { path: { reading_id: 9 } },
      body: { value: 223, unit: "page" },
    }),
  );
  expect(impactOccurred).toHaveBeenCalled();
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(homeCalls()).toBe(2); // pace and the others moved too: asked again
});

it("takes a typed page, and sends exactly that number as pages", async () => {
  renderReading([reading()]);
  fireEvent.click(await screen.findByRole("button", { name: /I'm on page/ }));
  const save = screen.getByRole("button", { name: "Save" });
  expect(save).toBeDisabled(); // nothing typed yet
  fireEvent.change(screen.getByLabelText("Page"), { target: { value: "216" } });
  fireEvent.click(save);
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  expect(post.mock.calls[0][1].body).toEqual({ value: 216, unit: "page" });
});

it("refuses a page beyond the book or a nonsense number before asking the server", async () => {
  renderReading([reading()]);
  fireEvent.click(await screen.findByRole("button", { name: /I'm on page/ }));
  const field = screen.getByLabelText("Page");
  for (const bad of ["369", "0", "-4", "2.5", ""]) {
    fireEvent.change(field, { target: { value: bad } });
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  }
  fireEvent.change(field, { target: { value: "368" } });
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled(); // the premise: a good value passes
  expect(post).not.toHaveBeenCalled();
});

it("shows an empty-but-correct state for an imported reading with no progress", async () => {
  renderReading([reading({ mine: null, pace: "0.00", others: [{ id: 2, first_name: "Софія", pct: null }] })]);
  expect(await screen.findByTestId("my-pct")).toHaveTextContent("0%");
  expect(screen.getByText("You have not logged a page yet")).toBeInTheDocument();
  expect(screen.getByText("nobody has started yet")).toBeInTheDocument();
  expect(screen.queryByTestId("pace-tick")).not.toBeInTheDocument();
  expect(screen.getByText("Софія")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /I'm on page/ })).toBeInTheDocument();
});

it("lets a book with no page count be logged as a percentage, never as a page", async () => {
  renderReading([reading({ book: { pages: null }, mine: { pct: "40.00", page: null }, pace: "50.00" })]);
  expect(await screen.findByTestId("my-pct")).toHaveTextContent("40%");
  expect(screen.queryByText(/page \d/)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /I'm on page/ })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "How far am I…" }));
  expect(screen.queryByLabelText("Page")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "50%" }));
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  expect(post.mock.calls[0][1].body).toEqual({ value: 50, unit: "percent" });
});

it("takes a typed percentage for a book with no page count", async () => {
  renderReading([reading({ book: { pages: null }, mine: null, pace: "0.00" })]);
  fireEvent.click(await screen.findByRole("button", { name: "How far am I…" }));
  fireEvent.change(screen.getByLabelText("Percent"), { target: { value: "35" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  expect(post.mock.calls[0][1].body).toEqual({ value: 35, unit: "percent" });
});

it("says why in the club's words when the server refuses, and never shows the server's text", async () => {
  renderReading([reading()]);
  post.mockResolvedValueOnce({ error: { detail: "reading 9 is closed for you" }, response: { status: 409 } });
  fireEvent.click(await screen.findByRole("button", { name: /I'm on page/ }));
  fireEvent.click(screen.getByRole("button", { name: /^223$/ }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("This reading is closed, or you are not in it");
  expect(screen.queryByText(/reading 9 is closed/)).not.toBeInTheDocument();
  expect(impactOccurred).not.toHaveBeenCalled(); // nothing was saved, so no pat on the back
  expect(screen.getByRole("dialog")).toBeInTheDocument(); // she can still try again
});

it("says so when the request itself fails, and lets her retry", async () => {
  renderReading([reading()]);
  post.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  fireEvent.click(await screen.findByRole("button", { name: /I'm on page/ }));
  fireEvent.click(screen.getByRole("button", { name: /^223$/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not save");
  fireEvent.click(screen.getByRole("button", { name: /^223$/ }));
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("does not send twice while the first save is on its way", async () => {
  renderReading([reading()]);
  let finish!: (v: unknown) => void;
  post.mockImplementationOnce(() => new Promise((resolve) => (finish = resolve)));
  fireEvent.click(await screen.findByRole("button", { name: /I'm on page/ }));
  fireEvent.click(screen.getByRole("button", { name: /^223$/ }));
  fireEvent.click(screen.getByRole("button", { name: /^223$/ }));
  expect(post).toHaveBeenCalledTimes(1);
  finish({ data: { pct: "60.00", page: 223 }, response: { status: 201 } });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("shows a loading state, then an error with a way to try again", async () => {
  get.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  renderReading([reading()]);
  expect(screen.getByRole("main")).toHaveAttribute("aria-busy", "true");
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not load");
  expect(screen.getByRole("main")).not.toHaveAttribute("role"); // the landmark survives
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("heading", { name: "Двір розколотої гармонії" })).toBeInTheDocument();
});

it("says plainly that nothing is being read when there are no readings", async () => {
  renderReading([]);
  expect(await screen.findByText("Nothing is being read right now")).toBeInTheDocument();
  expect(screen.queryByRole("article")).not.toBeInTheDocument();
});

it("fetches the cover through the API client when the book has one", async () => {
  renderReading([reading({ book: { has_cover: true } })]);
  await screen.findByRole("heading", { name: "Двір розколотої гармонії" });
  await waitFor(() =>
    expect(get).toHaveBeenCalledWith("/api/books/{book_id}/cover", expect.objectContaining({ params: { path: { book_id: 5 } } })),
  );
  expect(await screen.findByRole("img", { name: "Двір розколотої гармонії" })).toHaveAttribute("src", "blob:fake");
});

it("shows content exactly as entered, in either language, and translates only the interface", async () => {
  const long = "Дуже довга назва групи, яка не вміщається в один рядок і все одно має бути видно повністю";
  renderReading([reading({ group: long, joined: false, mine: null, pace: null })], "ua");
  expect(await screen.findByText(`група «${long}»`)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Двір розколотої гармонії" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Долучитись" })).toBeInTheDocument();
});

it("collapses a long list of readers but never hides her own row", async () => {
  const many = Array.from({ length: 9 }, (_, i) => ({ id: 20 + i, first_name: `Читачка ${i}`, pct: String(90 - i) }));
  renderReading([reading({ mine: { pct: "10.00", page: 37 }, others: many })]);
  await screen.findByRole("heading", { name: "Двір розколотої гармонії" });
  expect(screen.getAllByRole("listitem")).toHaveLength(6); // five from the top, plus her
  expect(screen.getByText("You")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /more/ }));
  expect(screen.getAllByRole("listitem")).toHaveLength(10);
});

it("shows the discussion in the club's time zone", async () => {
  renderReading([reading({ discussion: "2027-02-04T16:30:00Z" })]);
  expect(await screen.findByText(/discussion/)).toHaveTextContent("18:30"); // Kyiv is UTC+2 in winter
});

// jsdom loads no stylesheet, so layout rules are pinned on the stylesheet's own text. Every rule
// that styles this screen's text must be free to grow: a pixel width on it would clip a longer
// language. Only things that are pictures or marks, not words, may have a fixed size.
const FIXED_SIZE_ALLOWED = [
  ".cover",
  ".av",
  ".av.av-sm",
  ".bar",
  ".bar-fill",
  ".pace-tick",
  ".reading-banner::after", // a hairline
  '.tabbar-tab[aria-current="page"] i', // the disc behind the active tab's icon
];
// Whole selectors, not substrings: ".bar" must not excuse ".tabbar".
const isAllowed = (selector: string) => FIXED_SIZE_ALLOWED.some((a) => selector === a || selector.endsWith(" " + a));

function rulesOf(css: string): { selector: string; body: string }[] {
  return [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({
    selector: m[1].trim(),
    body: m[2],
  }));
}

/**
 * Whether a declaration block fixes a width or height in pixels. A safe-area inset is not a
 * size: `env(...)` and Telegram's inset variables count as zero, so `calc(15px + inset)` on
 * padding is fine and `width: calc(300px + inset)` is still a fixed 300px. A length mixed with
 * something fluid (%, vw, em, auto, ...) can still give way, so `calc(100% - 20px)` passes.
 * The one thing let through is a `min-height` floor with an inset: a floor grows with its text.
 */
function fixesASize(body: string): boolean {
  return body.split(";").some((declaration) => {
    const [property, ...rest] = declaration.split(":");
    const name = property.trim();
    if (!/^(min-|max-)?(width|height)$/.test(name)) return false;
    const raw = rest.join(":");
    const value = raw
      .replace(/env\([^()]*\)/g, "0px")
      .replace(/var\(--[\w-]*(?:safe|inset)[\w-]*(?:,[^()]*)?\)/g, "0px");
    if (!/(^|[^\w.])\d*\.?\d+px/.test(value)) return false;
    if (/%|\d(vw|vh|vi|vb|svh|dvh|lvh|em|rem|ch|fr)\b|\b(auto|min-content|max-content|fit-content)\b|var\(/.test(value)) return false;
    return !(name === "min-height" && value !== raw);
  });
}

it("gives nothing that carries words a fixed pixel width", () => {
  const ours = rulesOf(theme).filter(({ selector }) =>
    selector.split(",").some((s) => /(^|\s)\.(reading|sheet|chip|tabbar)/.test(s.trim())),
  );
  expect(ours.length).toBeGreaterThan(10); // the premise: the rules were found and read
  const offenders = ours.filter(({ selector, body }) => {
    const allowed = selector.split(",").every((s) => isAllowed(s.trim()));
    return fixesASize(body) && !allowed;
  });
  expect(offenders).toEqual([]);
});

it("still tells a fixed size from a fluid one, with or without a safe-area inset", () => {
  // Caught: a plain pixel size, and one an inset only pads.
  expect(fixesASize("width: 120px;")).toBe(true);
  expect(fixesASize("max-height: 90px")).toBe(true);
  expect(fixesASize("min-width: 44px;")).toBe(true);
  expect(fixesASize("width: calc(300px + env(safe-area-inset-left, 0px));")).toBe(true);
  expect(fixesASize("height: calc(48px + var(--safe-bottom));")).toBe(true);
  expect(fixesASize("width: calc(100px + 20px);")).toBe(true);
  // Allowed: fluid sizes, padding with an inset, and a min-height floor with an inset.
  expect(fixesASize("width: 100%;")).toBe(false);
  expect(fixesASize("width: calc(100% - 20px);")).toBe(false);
  expect(fixesASize("max-height: 90vh;")).toBe(false);
  expect(fixesASize("padding: 10px 7px calc(15px + var(--safe-bottom));")).toBe(false);
  expect(fixesASize("min-height: calc(48px + var(--safe-bottom));")).toBe(false);
});

// The viewport is opted into edge-to-edge (viewport-fit=cover), so the bar and the sheet must
// keep clear of the home indicator themselves. Telegram's variable first (Bot API 8.0), the
// browser's env() if Telegram does not set it, and zero if neither exists.
it("keeps the tab bar and the sheet clear of the home indicator", () => {
  const css = theme.replace(/\/\*[\s\S]*?\*\//g, "");
  const defined = /--safe-bottom\s*:([^;]*);/.exec(css)?.[1] ?? "";
  expect(defined).toMatch(/var\(\s*--tg-safe-area-inset-bottom\s*,\s*env\(\s*safe-area-inset-bottom\s*,\s*0px\s*\)\s*\)/);
  expect(defined).toMatch(/--tg-content-safe-area-inset-bottom/);
  for (const selector of [".tabbar", ".sheet"]) {
    const rule = rulesOf(theme).find((r) => r.selector === selector);
    expect(rule, selector).toBeDefined();
    expect(rule!.body, selector).toMatch(/padding[^;]*var\(--safe-bottom\)/);
  }
});
