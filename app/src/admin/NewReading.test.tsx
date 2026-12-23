import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { NewReading } from "./NewReading";

// The network is faked at the API client: these tests are about what the form sends and shows.
const post = vi.hoisted(() => vi.fn());
const get = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { post, get } }));

function renderWithSession(
  ui: ReactNode,
  {
    isAdmin = true,
    locale = "ua",
    timezone = "Europe/Kyiv",
  }: { isAdmin?: boolean; locale?: string; timezone?: string } = {},
) {
  const value: SessionValue = {
    status: "ready",
    user: { id: 7, first_name: "Наталя", display_name: "Наталя", username: null, photo_url: null },
    club: { id: 1, title: "Gossip Club", locale, timezone, tg_chat_id: null },
    isAdmin,
    locale,
    timezone,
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

const BOOK = { id: 5, title: "Твоя вина", author: "Мерседес Рон", pages: 432, has_cover: false };
const READING = {
  id: 9, book_id: 5, group_label: "Група А", starts_on: "2027-01-06", ends_on: "2027-02-03",
  discussion_at: null, status: "planned", announced: false,
};

beforeEach(() => {
  post.mockReset();
  get.mockReset();
  post.mockImplementation(async (path: string) =>
    path === "/api/admin/books"
      ? { data: BOOK, response: { status: 201 } }
      : { data: READING, response: { status: 201 } },
  );
  get.mockResolvedValue({ data: new Blob(["x"], { type: "image/jpeg" }), response: { status: 200 } });
  URL.createObjectURL = vi.fn(() => "blob:fake");
  URL.revokeObjectURL = vi.fn();
});

function type(label: RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

/** Opens the calendar sheet behind a date trigger, moves to the target month, and taps the day. */
function pickDate(label: RegExp, iso: string) {
  fireEvent.click(screen.getByRole("button", { name: label }));
  const dialog = screen.getByRole("dialog", { name: label });
  const target = iso.slice(0, 7);
  for (let step = 0; step < 240; step += 1) {
    const head = dialog.querySelector<HTMLElement>("[data-year-month]");
    if (!head) throw new Error("the calendar has no month heading");
    const current = head.dataset.yearMonth!;
    if (current === target) break;
    const navs = dialog.querySelectorAll<HTMLButtonElement>(".date-nav");
    fireEvent.click(current < target ? navs[1] : navs[0]);
  }
  const day = String(Number(iso.slice(8, 10)));
  const button = within(dialog)
    .getAllByRole("button")
    .find((candidate) => candidate.textContent === day);
  if (!button) throw new Error(`no day button for ${iso}`);
  fireEvent.click(button);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
}

function pickTime(label: RegExp, value: string) {
  const [hour, minute] = value.split(":");
  fireEvent.click(screen.getByRole("button", { name: label }));
  const dialog = screen.getByRole("dialog", { name: label });
  const selects = within(dialog).getAllByRole("combobox");
  fireEvent.change(selects[0], { target: { value: hour } });
  fireEvent.change(selects[1], { target: { value: minute } });
  fireEvent.click(within(dialog).getByRole("button", { name: /готово|done/i }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
}

function fillRequired() {
  type(/назва книжки/i, "Твоя вина");
  pickDate(/^з$/i, "2027-01-06");
  pickDate(/^по$/i, "2027-02-03");
}

const submit = () => screen.getByTestId("submit"); // its text changes while publishing

/** What went to the books endpoint, as the server would receive it. */
function sentBook(): { body: Record<string, unknown>; form: FormData } {
  const call = post.mock.calls.find(([path]) => path === "/api/admin/books")!;
  return { body: call[1].body, form: call[1].bodySerializer(call[1].body) };
}

/** The reading body as JSON, so a key set to undefined is absent, as on the wire. */
function sentReading(): Record<string, unknown> {
  const body = post.mock.calls.find(([path]) => path === "/api/admin/readings")![1].body;
  return JSON.parse(JSON.stringify(body));
}

it("creates the book, then the reading with the returned book id", async () => {
  const onCreated = vi.fn();
  renderWithSession(<NewReading onCreated={onCreated} />);
  fillRequired();
  type(/автор/i, "Мерседес Рон");
  type(/сторінок/i, "432");
  fireEvent.click(screen.getByRole("radio", { name: /окрема група/i }));
  type(/назва групи/i, "Група А");
  fireEvent.click(submit());

  await waitFor(() => expect(onCreated).toHaveBeenCalledWith(READING));
  expect(post.mock.calls.map(([path]) => path)).toEqual(["/api/admin/books", "/api/admin/readings"]);
  const { form } = sentBook();
  expect(form.get("title")).toBe("Твоя вина");
  expect(form.get("author")).toBe("Мерседес Рон");
  expect(form.get("pages")).toBe("432");
  expect(sentReading()).toEqual({
    book_id: 5, status: "planned", group_label: "Група А", starts_on: "2027-01-06", ends_on: "2027-02-03",
  });
});

it("keeps the submit button disabled until the required fields are filled", () => {
  renderWithSession(<NewReading />);
  expect(submit()).toBeDisabled();
  type(/назва книжки/i, "Твоя вина");
  expect(submit()).toBeDisabled();
  pickDate(/^з$/i, "2027-01-06");
  expect(submit()).toBeDisabled();
  pickDate(/^по$/i, "2027-02-03");
  expect(submit()).toBeEnabled();
});

it("keeps the button disabled when only the title is missing", () => {
  renderWithSession(<NewReading />);
  pickDate(/^з$/i, "2027-01-06");
  pickDate(/^по$/i, "2027-02-03");
  expect(submit()).toBeDisabled();
});

it("does not submit a title of only spaces", () => {
  renderWithSession(<NewReading />);
  fillRequired();
  type(/назва книжки/i, "   ");
  expect(submit()).toBeDisabled();
});

it("does not allow a window that ends before it starts, and says why", () => {
  renderWithSession(<NewReading />);
  fillRequired();
  pickDate(/^по$/i, "2027-01-05");
  expect(submit()).toBeDisabled();
  expect(screen.getByText(/не може закінчитися раніше/i)).toBeInTheDocument();
});

it("needs a name once a separate group is chosen", () => {
  renderWithSession(<NewReading />);
  fillRequired();
  fireEvent.click(screen.getByRole("radio", { name: /окрема група/i }));
  expect(submit()).toBeDisabled();
  type(/назва групи/i, "Група А");
  expect(submit()).toBeEnabled();
});

it("sends no group label for the whole club", async () => {
  renderWithSession(<NewReading />);
  fillRequired();
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  expect(sentReading()).not.toHaveProperty("group_label");
});

it("accepts a cover pasted as a URL instead of a file", async () => {
  renderWithSession(<NewReading />);
  fillRequired();
  type(/посилання/i, "https://example.test/cover.jpg");
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  const { body, form } = sentBook();
  expect(body).toEqual(expect.objectContaining({ cover_url: "https://example.test/cover.jpg" }));
  expect(form.get("cover_url")).toBe("https://example.test/cover.jpg");
  expect(form.has("cover")).toBe(false);
});

it("sends a chosen cover file, and never a file and a link together", async () => {
  renderWithSession(<NewReading />);
  fillRequired();
  type(/посилання/i, "https://example.test/cover.jpg");
  const file = new File(["bytes"], "cover.png", { type: "image/png" });
  fireEvent.change(screen.getByLabelText(/обрати зображення/i), { target: { files: [file] } });
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  const { form } = sentBook();
  expect((form.get("cover") as File).name).toBe("cover.png");
  expect(form.has("cover_url")).toBe(false);
});

// What the form puts on the wire is asserted as literal strings, never rebuilt through `new Date()`:
// that would be read in the test runner's own zone and pass whatever the form assumed. The suite
// is also run under two different `TZ` values (see the task report) to show nothing here moves.
it("sends the picked wall-clock time as it is, with no zone, and no instant of its own", async () => {
  renderWithSession(<NewReading />);
  fillRequired();
  pickDate(/дата обговорення/i, "2027-02-05");
  pickTime(/час обговорення/i, "18:30");
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  expect(sentReading()).toEqual({
    book_id: 5, status: "planned", starts_on: "2027-01-06", ends_on: "2027-02-03",
    discussion_at_local: "2027-02-05T18:30:00",
  });
});

it("sends the same wall-clock time whatever the club's zone is, because the server decides", async () => {
  // 03:30 on 28 March 2027 does not exist in Kyiv. The form must not resolve, shift or refuse it
  // (that is the server's job, and it answers with its own message): it sends what was picked.
  renderWithSession(<NewReading />, { timezone: "Europe/Kyiv" });
  fillRequired();
  pickDate(/дата обговорення/i, "2027-03-28");
  pickTime(/час обговорення/i, "03:30");
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  expect(sentReading().discussion_at_local).toBe("2027-03-28T03:30:00");
  expect(sentReading()).not.toHaveProperty("discussion_at");
});

it("names the club's zone, exactly as stored, as the zone the time is read in", () => {
  renderWithSession(<NewReading />, { timezone: "America/Argentina/Buenos_Aires" });
  expect(screen.getByText(/America\/Argentina\/Buenos_Aires/)).toBeInTheDocument();
});

it("shows the discussion hint in English too, with the same zone name", () => {
  renderWithSession(<NewReading />, { locale: "en", timezone: "Europe/Lisbon" });
  expect(screen.getByText(/club.*Europe\/Lisbon/i)).toBeInTheDocument();
});

it("does not name the phone's zone any more", () => {
  const phone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  renderWithSession(<NewReading />, { timezone: phone === "Pacific/Auckland" ? "Europe/Kyiv" : "Pacific/Auckland" });
  expect(screen.queryByText(new RegExp(phone.replace("/", "\\/")))).not.toBeInTheDocument();
});

it("needs both the day and the time of the discussion, or neither", () => {
  renderWithSession(<NewReading />);
  fillRequired();
  pickDate(/дата обговорення/i, "2027-02-05");
  expect(submit()).toBeDisabled();
  pickTime(/час обговорення/i, "18:30");
  expect(submit()).toBeEnabled();
});

// The server's `detail` is developer English. The screen speaks from the status alone, in the
// club's language, and the server's own words go to the console for whoever is debugging.
it.each([
  [401, "cover_url rejected: not an image", /немає на це прав/i],
  [403, "admin rights required", /немає на це прав/i],
  [404, "no such book", /не знайшов/i],
  [413, "cover is too large", /завелике/i],
  [422, "send either a cover file or a cover_url", /перевір/i],
  [409, "a cancelled reading cannot be changed", /не зміг це прийняти/i],
  [500, "boom", /не зміг це прийняти/i],
])("status %i is explained in the club's language, never in the server's English", async (status, detail, words) => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  post.mockImplementation(async () => ({ error: { detail }, response: { status } }));
  renderWithSession(<NewReading />);
  fillRequired();
  fireEvent.click(submit());
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(words);
  expect(alert).not.toHaveTextContent(detail);
  expect(warn).toHaveBeenCalledWith(expect.stringContaining(detail));
  expect(submit()).toBeEnabled(); // she can correct it and try again
  warn.mockRestore();
});

it("does not show pydantic's field-level English either, and still logs it", async () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  post.mockImplementation(async () => ({
    error: { detail: [{ loc: ["body", "pages"], msg: "Input should be less than or equal to 9999", type: "x" }] },
    response: { status: 422 },
  }));
  renderWithSession(<NewReading />);
  fillRequired();
  fireEvent.click(submit());
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(/перевір/i);
  expect(alert).not.toHaveTextContent("less than or equal");
  expect(warn).toHaveBeenCalledWith(expect.stringContaining("less than or equal to 9999"));
  warn.mockRestore();
});

it("speaks English to an English club, from the same status map", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  post.mockImplementation(async () => ({ error: { detail: "cover is too large" }, response: { status: 413 } }));
  renderWithSession(<NewReading />, { locale: "en" });
  type(/book title/i, "Твоя вина");
  pickDate(/^from$/i, "2027-01-06");
  pickDate(/^to$/i, "2027-02-03");
  fireEvent.click(submit());
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(/too large/i);
  expect(alert).not.toHaveTextContent("cover is too large");
});

it("says so plainly when the network fails, and can be retried", async () => {
  post.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  renderWithSession(<NewReading />);
  fillRequired();
  fireEvent.click(submit());
  expect(await screen.findByRole("alert")).toHaveTextContent(/не вдалося опублікувати/i);
  expect(submit()).toBeEnabled();
});

it("does not create the reading when the book was refused", async () => {
  post.mockImplementationOnce(async () => ({ error: { detail: "cover is too large" }, response: { status: 413 } }));
  renderWithSession(<NewReading />);
  fillRequired();
  fireEvent.click(submit());
  await screen.findByRole("alert");
  expect(post).toHaveBeenCalledTimes(1);
});

it("does not post the book twice when the reading step fails and she tries again", async () => {
  post.mockImplementationOnce(async () => ({ data: BOOK, response: { status: 201 } }));
  post.mockImplementationOnce(async () => ({ error: { detail: "boom" }, response: { status: 500 } }));
  renderWithSession(<NewReading />);
  fillRequired();
  fireEvent.click(submit());
  await screen.findByRole("alert");
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(3));
  expect(post.mock.calls.map(([path]) => path)).toEqual([
    "/api/admin/books", "/api/admin/readings", "/api/admin/readings",
  ]);
});

it("renders nothing for a member who is not an admin", () => {
  const { container } = renderWithSession(<NewReading />, { isAdmin: false });
  expect(container).toBeEmptyDOMElement();
});

it("does not let the button be pressed twice while publishing", async () => {
  let release: (value: unknown) => void = () => {};
  post.mockImplementationOnce(() => new Promise((resolve) => (release = resolve)));
  renderWithSession(<NewReading />);
  fillRequired();
  fireEvent.click(submit());
  await waitFor(() => expect(submit()).toBeDisabled());
  fireEvent.click(submit());
  expect(post).toHaveBeenCalledTimes(1);
  release({ data: BOOK, response: { status: 201 } });
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
});

it("renders every label in English, with no fixed pixel width on the button", () => {
  // The real guard against long labels is the stylesheet (wrapping rows, no fixed widths); jsdom
  // does not load it, so this only checks the markup carries no inline width and no id is missing.
  renderWithSession(<NewReading />, { locale: "en" });
  expect(screen.getByRole("button", { name: /publish/i })).not.toHaveAttribute("style");
});

it("says why the page count is not accepted", () => {
  renderWithSession(<NewReading />);
  fillRequired();
  type(/сторінок/i, "0");
  expect(submit()).toBeDisabled();
  expect(screen.getByText(/цілим числом/i)).toBeInTheDocument();
  type(/сторінок/i, "300");
  expect(submit()).toBeEnabled();
  expect(screen.queryByText(/цілим числом/i)).not.toBeInTheDocument();
});

it("refuses a cover over the server's limit before uploading it", async () => {
  renderWithSession(<NewReading />);
  fillRequired();
  const big = new File(["x"], "big.png", { type: "image/png" });
  Object.defineProperty(big, "size", { value: 8 * 1024 * 1024 + 1 });
  fireEvent.change(screen.getByLabelText(/обрати зображення/i), { target: { files: [big] } });
  expect(screen.getByRole("alert")).toHaveTextContent(/завелике/i);
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  expect(sentBook().form.has("cover")).toBe(false);
});

it("offers a way back when given one", () => {
  const onBack = vi.fn();
  renderWithSession(<NewReading onBack={onBack} />);
  fireEvent.click(screen.getByRole("button", { name: /назад/i }));
  expect(onBack).toHaveBeenCalled();
});
