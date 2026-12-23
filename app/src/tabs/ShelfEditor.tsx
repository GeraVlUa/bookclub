import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { components } from "../api/types";
import { useT } from "../i18n";
import { CoverPicker } from "../admin/CoverPicker";
import { Cover } from "../ui/Cover";
import { DateField } from "../ui/DateField";

type ShelfItem = components["schemas"]["ShelfItem"];
type ShelfStatus = ShelfItem["status"];
type EditBody = components["schemas"]["Body_edit_book_api_books__book_id__patch"];
type AddBody = components["schemas"]["Body_add_book_api_books_post"];

const STATUSES: ShelfStatus[] = ["read", "reading", "own"];
const STATUS_LABEL: Record<ShelfStatus, string> = {
  read: "shelf-status-read",
  reading: "shelf-status-reading",
  own: "shelf-status-own",
};
const RATINGS = [1, 2, 3, 4, 5];

function serverDetail(error: unknown): string {
  const detail = (error as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => (item as { msg?: unknown })?.msg)
      .filter((msg) => typeof msg === "string")
      .join("; ");
  }
  return "";
}

function refusalMessageId(status: number | undefined): string {
  if (status === 403) return "shelf-error-forbidden";
  if (status === 404) return "shelf-error-missing";
  if (status === 413) return "shelf-error-too-large";
  if (status === 422) return "shelf-error-invalid";
  return "shelf-error-refused";
}

function formData(body: Record<string, unknown> | undefined): FormData {
  const form = new FormData();
  for (const [name, value] of Object.entries(body ?? {})) {
    if (value === undefined || value === null) continue;
    form.append(name, value instanceof Blob ? value : String(value));
  }
  return form;
}

export function ShelfEditor({
  item,
  onClose,
  onSaved,
}: {
  /** The shelf entry being changed; omitted for a new book. */
  item?: ShelfItem;
  onClose: () => void;
  onSaved: () => void;
}) {
  const t = useT();
  const titleId = useId();
  const statusName = useId();
  const sheetRef = useRef<HTMLDivElement>(null);

  const isEdit = item !== undefined;
  const editable = !item || item.can_edit;

  const [title, setTitle] = useState(item?.book.title ?? "");
  const [author, setAuthor] = useState(item?.book.author ?? "");
  const [pages, setPages] = useState(item?.book.pages != null ? String(item.book.pages) : "");
  const [status, setStatus] = useState<ShelfStatus>(item?.status ?? "own");
  const [rating, setRating] = useState<number | null>(item?.rating ?? null);
  const [finishedOn, setFinishedOn] = useState(item?.finished_on ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [coverUrl, setCoverUrl] = useState("");
  const [pending, setPending] = useState<"save" | "delete" | null>(null);
  const [errorId, setErrorId] = useState<string | null>(null);

  useEffect(() => {
    sheetRef.current?.focus();
  }, []);

  const pagesValid = pages === "" || (Number.isInteger(Number(pages)) && Number(pages) >= 1);
  const canSubmit = pending === null && (!editable || (title.trim() !== "" && pagesValid));
  const showExistingCover =
    isEdit && item.book.has_cover && file === null && coverUrl.trim() === "";

  function changeStatus(next: ShelfStatus) {
    setStatus(next);
    if (next !== "read") {
      setRating(null);
      setFinishedOn("");
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!canSubmit) return;
    setPending("save");
    setErrorId(null);
    try {
      if (!item) {
        const body: AddBody = {
          title: title.trim(),
          author: author.trim() || undefined,
          pages: pages === "" ? undefined : Number(pages),
          status,
          rating: status === "read" && rating !== null ? rating : undefined,
          finished_on: status === "read" && finishedOn ? finishedOn : undefined,
          cover: file ? (file as unknown as string) : undefined,
          cover_url: coverUrl.trim() || undefined,
        };
        const { data, response, error } = await api.post("/api/books", {
          body,
          bodySerializer: formData,
        });
        if (!data) {
          console.warn(`The server refused the shelf save (${response.status}): ${serverDetail(error)}`);
          setErrorId(refusalMessageId(response.status));
          return;
        }
      } else {
        const body: EditBody = {
          status,
          clear_author: false,
          clear_pages: false,
          clear_rating: false,
          clear_finished_on: false,
        };
        if (editable) {
          body.title = title.trim();
          const trimmedAuthor = author.trim();
          if (trimmedAuthor) body.author = trimmedAuthor;
          else body.clear_author = true;
          if (pages === "") body.clear_pages = true;
          else body.pages = Number(pages);
          if (file) body.cover = file as unknown as string;
          else if (coverUrl.trim()) body.cover_url = coverUrl.trim();
        }
        if (status === "read") {
          if (rating !== null) body.rating = rating;
          else body.clear_rating = true;
          if (finishedOn) body.finished_on = finishedOn;
          else if (item.status === "read") body.clear_finished_on = true;
        }
        const { data, response, error } = await api.patch("/api/books/{book_id}", {
          params: { path: { book_id: item.book.id } },
          body,
          bodySerializer: formData,
        });
        if (!data) {
          console.warn(`The server refused the shelf save (${response.status}): ${serverDetail(error)}`);
          setErrorId(refusalMessageId(response.status));
          return;
        }
      }
      onSaved();
    } catch {
      setErrorId("shelf-error-generic");
    } finally {
      setPending(null);
    }
  }

  async function remove() {
    if (!item || pending !== null) return;
    setPending("delete");
    setErrorId(null);
    try {
      const { response, error } = await api.del("/api/books/{book_id}", {
        params: { path: { book_id: item.book.id } },
      });
      if (!response.ok) {
        console.warn(`The server refused the shelf removal (${response.status}): ${serverDetail(error)}`);
        setErrorId(refusalMessageId(response.status));
        return;
      }
      onSaved();
    } catch {
      setErrorId("shelf-error-generic");
    } finally {
      setPending(null);
    }
  }

  function close() {
    if (pending === null) onClose();
  }

  return (
    <div
      className="sheet-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") close();
      }}
    >
      <div
        className="sheet shelf-sheet"
        ref={sheetRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <div className="sheet-head">
          <h2 id={titleId}>{t(isEdit ? "shelf-edit-title" : "shelf-add-title")}</h2>
          <button
            type="button"
            className="sheet-close"
            aria-label={t("shelf-close")}
            disabled={pending !== null}
            onClick={close}
          >
            ✕
          </button>
        </div>

        <form onSubmit={save}>
          {editable ? (
            <>
              <span className="label">{t("new-reading-cover")}</span>
              {showExistingCover && (
                <div className="shelf-current-cover">
                  <Cover
                    bookId={item.book.id}
                    hasCover={item.book.has_cover}
                    title={item.book.title}
                  />
                </div>
              )}
              <CoverPicker file={file} url={coverUrl} onFile={setFile} onUrl={setCoverUrl} />

              <label className="stack">
                <span className="label">{t("shelf-title-field")}</span>
                <input
                  className="field"
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder={t("shelf-title-placeholder")}
                />
              </label>
              <div className="two">
                <label className="stack">
                  <span className="label">{t("shelf-author")}</span>
                  <input
                    className="field"
                    value={author}
                    onChange={(event) => setAuthor(event.target.value)}
                    placeholder={t("shelf-author-placeholder")}
                  />
                </label>
                <label className="stack">
                  <span className="label">{t("shelf-pages")}</span>
                  <input
                    className="field"
                    type="number"
                    inputMode="numeric"
                    min={1}
                    value={pages}
                    onChange={(event) => setPages(event.target.value)}
                    placeholder={t("shelf-pages-placeholder")}
                  />
                </label>
              </div>
              {!pagesValid && <p className="hint problem">{t("shelf-pages-invalid")}</p>}
            </>
          ) : (
            item && (
              <div className="card shelf-readonly">
                <Cover
                  bookId={item.book.id}
                  hasCover={item.book.has_cover}
                  title={item.book.title}
                />
                <div className="shelf-readonly-info">
                  <b>{item.book.title}</b>
                  {item.book.author && <span>{item.book.author}</span>}
                  <small>{t("shelf-error-forbidden")}</small>
                </div>
              </div>
            )
          )}

          <span className="label">{t("shelf-status-label")}</span>
          <div className="seg" role="radiogroup" aria-label={t("shelf-status-label")}>
            {STATUSES.map((value) => (
              <label key={value} className={status === value ? "on" : ""}>
                <input
                  type="radio"
                  name={statusName}
                  className="visually-hidden"
                  checked={status === value}
                  onChange={() => changeStatus(value)}
                />
                {t(STATUS_LABEL[value])}
              </label>
            ))}
          </div>

          {status === "read" && (
            <>
              <span className="label">{t("shelf-rating")}</span>
              <div className="rating-picker" role="group" aria-label={t("shelf-rating")}>
                {RATINGS.map((n) => (
                  <button
                    key={n}
                    type="button"
                    className={rating !== null && n <= rating ? "rating-kiss on" : "rating-kiss"}
                    aria-label={t("shelf-rating-value", { n })}
                    aria-pressed={rating === n}
                    onClick={() => setRating(n)}
                  >
                    💋
                  </button>
                ))}
                <button
                  type="button"
                  className="btn soft rating-clear"
                  aria-pressed={rating === null}
                  onClick={() => setRating(null)}
                >
                  {t("shelf-rating-clear")}
                </button>
              </div>

              <div className="stack">
                <span className="label">{t("shelf-finished-on")}</span>
                <DateField
                  label={t("shelf-finished-on")}
                  value={finishedOn}
                  onChange={setFinishedOn}
                  placeholder={t("shelf-finished-placeholder")}
                />
              </div>
            </>
          )}

          {errorId && (
            <p className="hint problem" role="alert">
              {t(errorId)}
            </p>
          )}

          <button type="submit" className="cta" disabled={!canSubmit} aria-busy={pending === "save"}>
            {t(pending === "save" ? "shelf-saving" : "shelf-save")}
          </button>
          {isEdit && (
            <button
              type="button"
              className="btn soft shelf-delete"
              disabled={pending !== null}
              onClick={() => void remove()}
            >
              {t(pending === "delete" ? "shelf-deleting" : "shelf-delete")}
            </button>
          )}
        </form>
      </div>
    </div>
  );
}
