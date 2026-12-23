import { useRef, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { components } from "../api/types";
import { useT } from "../i18n";
import { useSession } from "../session";
import { Cover } from "../ui/Cover";
import { CoverPicker } from "./CoverPicker";

type Reading = components["schemas"]["ReadingOut"];
type Book = components["schemas"]["BookOut"];

/**
 * The server's `detail` is developer English ("cover is too large", pydantic's "Input should be
 * ..."), so it is never shown. It is logged for whoever is debugging, and the screen speaks from
 * the HTTP status alone, in the club's language. Literal ids, so the strings can be searched for.
 */
function serverDetail(error: unknown): string {
  const detail = (error as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => (item as { msg?: unknown })?.msg).filter((m) => typeof m === "string").join("; ");
  }
  return "";
}

function refusalMessageId(status: number | undefined): string {
  if (status === 401 || status === 403) return "new-reading-error-forbidden";
  if (status === 404) return "new-reading-error-missing";
  if (status === 413) return "new-reading-error-too-large";
  if (status === 422) return "new-reading-error-invalid";
  return "new-reading-error-refused"; // 409, 5xx, anything the status alone cannot explain
}

/** The server answered, but said no. Carries the status; the screen is chosen from that. */
class Refused extends Error {
  constructor(readonly status: number | undefined) {
    super(`refused with status ${status}`);
  }
}

function refusal(error: unknown, response: { status?: number } | undefined): Refused {
  console.warn(`The server refused the request (${response?.status}): ${serverDetail(error)}`);
  return new Refused(response?.status);
}

/**
 * The admin's new-reading form: creates the book (with its cover), then the reading.
 * It does not announce anything in the group; that is a separate step, later.
 *
 * The discussion time is a club event, so it is typed as a wall-clock date and time and sent as
 * exactly that (`discussion_at_local`, no zone). The server reads it in the club's zone, which the
 * session reports for display only: nothing here computes an instant, so the phone's own zone,
 * and the clock-change hours the browser cannot be trusted with, never come into it.
 */
export function NewReading({
  onCreated,
  onBack,
}: {
  onCreated?: (reading: Reading) => void;
  onBack?: () => void;
}) {
  const t = useT();
  const { isAdmin, timezone } = useSession();

  const [file, setFile] = useState<File | null>(null);
  const [coverUrl, setCoverUrl] = useState("");
  const [title, setTitle] = useState("");
  const [author, setAuthor] = useState("");
  const [pages, setPages] = useState("");
  const [startsOn, setStartsOn] = useState("");
  const [endsOn, setEndsOn] = useState("");
  const [discussionDate, setDiscussionDate] = useState("");
  const [discussionTime, setDiscussionTime] = useState("");
  const [separateGroup, setSeparateGroup] = useState(false);
  const [groupLabel, setGroupLabel] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Book | null>(null);
  // A book that was created but whose reading failed: a retry reuses it rather than adding a
  // second copy, as long as nothing about the book has changed since.
  const created = useRef<{ key: string; book: Book } | null>(null);

  if (!isAdmin) return null;

  const trimmedTitle = title.trim();
  const windowReversed = startsOn !== "" && endsOn !== "" && endsOn < startsOn;
  const pagesValid = pages === "" || (Number.isInteger(Number(pages)) && Number(pages) >= 1);
  const discussionValid = (discussionDate === "") === (discussionTime === "");
  const groupValid = !separateGroup || groupLabel.trim() !== "";
  const canSubmit =
    !busy && trimmedTitle !== "" && startsOn !== "" && endsOn !== "" && !windowReversed &&
    pagesValid && discussionValid && groupValid;

  async function createBook(): Promise<Book> {
    const key = JSON.stringify([trimmedTitle, author, pages, coverUrl, file && [file.name, file.size, file.lastModified]]);
    if (created.current?.key === key) return created.current.book;

    const { data, error, response } = await api.post("/api/admin/books", {
      body: {
        title: trimmedTitle,
        author: author.trim() || undefined,
        pages: pages === "" ? undefined : Number(pages),
        cover_url: coverUrl.trim() || undefined,
        // The generated type calls an uploaded file a string; the serializer below sends the File.
        cover: file ? (file as unknown as string) : undefined,
      },
      bodySerializer(body) {
        const form = new FormData();
        for (const [name, value] of Object.entries(body ?? {}) as [string, unknown][]) {
          if (value === undefined || value === null) continue;
          form.append(name, value instanceof Blob ? value : String(value));
        }
        return form;
      },
    });
    if (!data) throw refusal(error, response);
    created.current = { key, book: data };
    return data;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      const book = await createBook();
      const { data, error, response } = await api.post("/api/admin/readings", {
        body: {
          book_id: book.id,
          status: "planned", // the server's default, but the generated type makes it required
          group_label: separateGroup ? groupLabel.trim() : undefined,
          starts_on: startsOn,
          ends_on: endsOn,
          // A time input answers "HH:MM", or "HH:MM:SS" when seconds are enabled.
          discussion_at_local: discussionDate
            ? `${discussionDate}T${discussionTime.length === 5 ? `${discussionTime}:00` : discussionTime}`
            : undefined,
        },
      });
      if (!data) throw refusal(error, response);
      setDone(book);
      onCreated?.(data);
    } catch (failure) {
      setError(t(failure instanceof Refused ? refusalMessageId(failure.status) : "new-reading-error-generic"));
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <main className="new-reading">
        <header className="nav">
          {onBack && (
            <button type="button" className="back" onClick={onBack} aria-label={t("new-reading-back")}>
              ‹
            </button>
          )}
          <h1>{t("new-reading-title")}</h1>
        </header>
        <div className="body">
          <div className="card done">
            <Cover bookId={done.id} hasCover={done.has_cover} title={done.title} />
            <div>
              <h2>{t("new-reading-done")}</h2>
              <b className="content">{done.title}</b>
            </div>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className="new-reading">
      <header className="nav">
        {onBack && (
          <button type="button" className="back" onClick={onBack} aria-label={t("new-reading-back")}>
            ‹
          </button>
        )}
        <h1>{t("new-reading-title")}</h1>
      </header>
      <form className="body" onSubmit={submit}>
        <span className="label">{t("new-reading-cover")}</span>
        <CoverPicker file={file} url={coverUrl} onFile={setFile} onUrl={setCoverUrl} />

        <span className="label">{t("new-reading-book")}</span>
        <label className="stack">
          <span className="visually-hidden">{t("new-reading-book-title")}</span>
          <input className="field" value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t("new-reading-book-title")} />
        </label>
        <div className="two">
          <label className="stack">
            <span className="visually-hidden">{t("new-reading-author")}</span>
            <input className="field" value={author} onChange={(e) => setAuthor(e.target.value)} placeholder={t("new-reading-author")} />
          </label>
          <label className="stack">
            <span className="visually-hidden">{t("new-reading-pages")}</span>
            <input
              className="field"
              type="number"
              inputMode="numeric"
              min={1}
              value={pages}
              onChange={(e) => setPages(e.target.value)}
              placeholder={t("new-reading-pages")}
            />
          </label>
        </div>
        {!pagesValid && <p className="hint problem">{t("new-reading-pages-invalid")}</p>}

        <span className="label">{t("new-reading-when")}</span>
        <div className="two">
          <label className="stack">
            <span className="visually-hidden">{t("new-reading-starts")}</span>
            <input className="field" type="date" value={startsOn} onChange={(e) => setStartsOn(e.target.value)} />
          </label>
          <label className="stack">
            <span className="visually-hidden">{t("new-reading-ends")}</span>
            <input className="field" type="date" value={endsOn} onChange={(e) => setEndsOn(e.target.value)} />
          </label>
        </div>
        {windowReversed && <p className="hint problem">{t("new-reading-window-order")}</p>}

        <span className="label">{t("new-reading-discussion")}</span>
        <div className="two">
          <label className="stack">
            <span className="visually-hidden">{t("new-reading-discussion-date")}</span>
            <input className="field" type="date" value={discussionDate} onChange={(e) => setDiscussionDate(e.target.value)} />
          </label>
          <label className="stack">
            <span className="visually-hidden">{t("new-reading-discussion-time")}</span>
            <input className="field" type="time" value={discussionTime} onChange={(e) => setDiscussionTime(e.target.value)} />
          </label>
        </div>
        {timezone && <p className="hint">{t("new-reading-discussion-zone", { zone: timezone })}</p>}

        <span className="label">{t("new-reading-audience")}</span>
        <div className="seg" role="radiogroup" aria-label={t("new-reading-audience")}>
          <label className={separateGroup ? "" : "on"}>
            <input type="radio" name="audience" className="visually-hidden" checked={!separateGroup} onChange={() => setSeparateGroup(false)} />
            {t("new-reading-everyone")}
          </label>
          <label className={separateGroup ? "on" : ""}>
            <input type="radio" name="audience" className="visually-hidden" checked={separateGroup} onChange={() => setSeparateGroup(true)} />
            {t("new-reading-group")}
          </label>
        </div>
        {separateGroup && (
          <label className="stack group-label">
            <span className="visually-hidden">{t("new-reading-group-label")}</span>
            <input className="field" value={groupLabel} onChange={(e) => setGroupLabel(e.target.value)} placeholder={t("new-reading-group-label")} />
          </label>
        )}

        {error && (
          <p className="hint problem" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="cta" data-testid="submit" disabled={!canSubmit}>
          {busy ? t("new-reading-submitting") : t("new-reading-submit")}
        </button>
        <p className="hint">{t("new-reading-admins-only")}</p>
      </form>
    </main>
  );
}
