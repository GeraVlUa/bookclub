import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/types";
import { useT } from "../i18n";
import { useSession } from "../session";
import { Cover } from "../ui/Cover";
import { formatNumber, formatPlainDay } from "../ui/date";
import { initial } from "../ui/initial";
import { personName } from "../ui/name";
import { DeleteNoteSheet, NoteEditor } from "./NoteEditor";

type Book = components["schemas"]["BookOut"];
type Note = components["schemas"]["NoteOut"];
type Contexts = components["schemas"]["NotesContextsOut"];
type LockedSummary = components["schemas"]["LockedNotesOut"];
type ShelfStatus = components["schemas"]["ShelfNoteContext"]["status"];
type Scope = "mine" | "all";
type View = "notes" | "history";

const SCOPE_LABEL: Record<Scope, string> = {
  mine: "notes-scope-mine",
  all: "notes-scope-all",
};
const SHELF_STATUS_LABEL: Record<ShelfStatus, string> = {
  read: "shelf-status-read",
  reading: "shelf-status-reading",
  own: "shelf-status-own",
};

type ContextsState =
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; data: Contexts };

type NotesState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; items: Note[] };

type EditorState = { mode: "add" } | { mode: "edit"; note: Note };

function allContextBooks(data: Contexts): Book[] {
  const seen = new Set<number>();
  const result: Book[] = [];
  for (const item of [
    ...data.current.map((entry) => entry.book),
    ...data.shelf.map((entry) => entry.book),
    ...data.history.map((entry) => entry.book),
  ]) {
    if (seen.has(item.id)) continue;
    seen.add(item.id);
    result.push(item);
  }
  return result;
}

/** Thoughts: thoughts about a book, filtered on the server so spoilers never reach the app. */
export function Notes() {
  const t = useT();
  const { locale } = useSession();

  const [contexts, setContexts] = useState<ContextsState>({ status: "loading" });
  const [contextsReload, setContextsReload] = useState(0);
  const [selectedBook, setSelectedBook] = useState<Book | null>(null);
  const [scope, setScope] = useState<Scope>("mine");
  const [view, setView] = useState<View>("notes");
  const [fromHistory, setFromHistory] = useState(false);
  const [notesState, setNotesState] = useState<NotesState>({ status: "idle" });
  const [locked, setLocked] = useState<LockedSummary | null>(null);
  const [notesReload, setNotesReload] = useState(0);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [editor, setEditor] = useState<EditorState | null>(null);
  const [deleting, setDeleting] = useState<Note | null>(null);

  useEffect(() => {
    let current = true;
    setContexts((prev) => (prev.status === "ready" ? prev : { status: "loading" }));
    void (async () => {
      try {
        const { data } = await api.get("/api/notes/contexts");
        if (!current) return;
        if (!data) {
          setContexts((prev) => (prev.status === "ready" ? prev : { status: "error" }));
          return;
        }
        setContexts({ status: "ready", data });
        setSelectedBook((prev) => {
          if (prev) {
            const fresh = allContextBooks(data).find((book) => book.id === prev.id);
            if (fresh) return fresh;
          }
          return data.current[0]?.book ?? data.shelf[0]?.book ?? null;
        });
      } catch {
        if (!current) return;
        setContexts((prev) => (prev.status === "ready" ? prev : { status: "error" }));
      }
    })();
    return () => {
      current = false;
    };
  }, [contextsReload]);

  useEffect(() => {
    if (!selectedBook) {
      setNotesState({ status: "idle" });
      setLocked(null);
      return;
    }
    let current = true;
    setNotesState({ status: "loading" });
    setLocked(null);
    void (async () => {
      const [notesResult, lockedResult] = await Promise.allSettled([
        api.get("/api/books/{book_id}/notes", {
          params: { path: { book_id: selectedBook.id }, query: { scope } },
        }),
        api.get("/api/books/{book_id}/notes/locked", {
          params: { path: { book_id: selectedBook.id } },
        }),
      ]);
      if (!current) return;
      if (notesResult.status === "fulfilled" && notesResult.value.data) {
        setNotesState({ status: "ready", items: notesResult.value.data.items });
      } else {
        setNotesState({ status: "error" });
      }
      if (lockedResult.status === "fulfilled" && lockedResult.value.data) {
        setLocked(lockedResult.value.data);
      }
    })();
    return () => {
      current = false;
    };
  }, [selectedBook, scope, notesReload]);

  function anchorLabel(note: Note): string {
    const { anchor } = note;
    if (anchor.unit === "page") {
      const page = anchor.page ?? Math.trunc(Number(anchor.value));
      return t("notes-anchor-page", { page: formatNumber(locale, page) });
    }
    return t("notes-anchor-percent", {
      pct: formatNumber(locale, Number(anchor.value)),
    });
  }

  function lockedLabel(summary: LockedSummary): string {
    if (
      summary.from_page !== null &&
      summary.from_page !== undefined &&
      summary.to_page !== null &&
      summary.to_page !== undefined
    ) {
      return t("notes-locked-pages", {
        count: summary.count,
        from: formatNumber(locale, summary.from_page),
        to: formatNumber(locale, summary.to_page),
      });
    }
    return t("notes-locked-percent", {
      count: summary.count,
      from: formatNumber(locale, Number(summary.from_pct ?? 0)),
      to: formatNumber(locale, Number(summary.to_pct ?? 0)),
    });
  }

  function refreshThoughts() {
    setNotesReload((n) => n + 1);
    setContextsReload((n) => n + 1);
  }

  function pickBook(book: Book, fromHistoryList = false) {
    setSelectedBook(book);
    setFromHistory(fromHistoryList);
    setView("notes");
    setScope("mine");
    setPickerOpen(false);
  }

  function leaveHistory() {
    const first =
      contexts.status === "ready"
        ? contexts.data.current[0]?.book ?? contexts.data.shelf[0]?.book ?? null
        : null;
    setSelectedBook(first);
    setFromHistory(false);
    setView("notes");
  }

  return (
    <main className="notes">
      {view === "history" ? (
        <header className="nav">
          <button
            type="button"
            className="back notes-back"
            aria-label={t("notes-history-back")}
            onClick={leaveHistory}
          >
            ‹
          </button>
          <h1>{t("notes-history-title")}</h1>
        </header>
      ) : (
        <header className="nav notes-nav">
          {fromHistory && (
            <button
              type="button"
              className="back notes-back"
              aria-label={t("notes-history-back")}
              onClick={() => setView("history")}
            >
              ‹
            </button>
          )}
          <h1>{t("notes-title")}</h1>
          <button
            type="button"
            className="notes-add"
            aria-label={t("notes-add-aria")}
            disabled={!selectedBook}
            onClick={() => selectedBook && setEditor({ mode: "add" })}
          >
            {t("notes-add")}
          </button>
        </header>
      )}

      <div className="body notes-body">
        {contexts.status === "loading" && (
          <div className="card empty-card" aria-busy="true">
            <p>{t("notes-loading")}</p>
          </div>
        )}
        {contexts.status === "error" && (
          <div className="card empty-card notes-error">
            <p role="alert">{t("notes-load-failed")}</p>
            <button
              type="button"
              className="btn"
              onClick={() => setContextsReload((n) => n + 1)}
            >
              {t("notes-retry")}
            </button>
          </div>
        )}
        {contexts.status === "ready" && view === "history" && (
          <>
            {contexts.data.history.length === 0 ? (
              <div className="card empty-card notes-empty">
                <p>{t("notes-no-thoughts")}</p>
              </div>
            ) : (
              <div className="card notes-history-list">
                {contexts.data.history.map((entry) => {
                  const { book, reading } = entry;
                  return (
                    <button
                      key={book.id}
                      type="button"
                      className="notes-book-row"
                      aria-current={selectedBook?.id === book.id ? "true" : undefined}
                      onClick={() => pickBook(book, true)}
                    >
                      <Cover
                        bookId={book.id}
                        hasCover={book.has_cover}
                        title={book.title}
                      />
                      <span className="lrow-text">
                        <b>{book.title}</b>
                        {book.author && <small>{book.author}</small>}
                        {reading.ends_on && (
                          <small>
                            {t("shelf-finished-date", {
                              date: formatPlainDay(locale, reading.ends_on),
                            })}
                          </small>
                        )}
                      </span>
                      <span className="ch" aria-hidden="true">
                        ›
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </>
        )}
        {contexts.status === "ready" && view === "notes" && (
          <>
            {!selectedBook ? (
              <div className="card empty-card notes-empty">
                <h2>{t("notes-empty-title")}</h2>
                <p>{t("notes-empty-body")}</p>
                {allContextBooks(contexts.data).length > 0 && (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => setPickerOpen(true)}
                  >
                    {t("notes-pick-book")}
                  </button>
                )}
              </div>
            ) : (
              <>
                <button
                  type="button"
                  className="card notes-book-switch"
                  aria-label={t("notes-change-book")}
                  onClick={() => setPickerOpen(true)}
                >
                  <Cover
                    bookId={selectedBook.id}
                    hasCover={selectedBook.has_cover}
                    title={selectedBook.title}
                  />
                  <span className="notes-book-switch-text">
                    <b>{selectedBook.title}</b>
                    {selectedBook.author && <small>{selectedBook.author}</small>}
                  </span>
                  <span className="ch" aria-hidden="true">
                    ▾
                  </span>
                </button>

                <div
                  className="seg notes-scope"
                  role="radiogroup"
                  aria-label={t("notes-scope-label")}
                >
                  {(["mine", "all"] as const).map((value) => (
                    <label key={value} className={scope === value ? "on" : ""}>
                      <input
                        type="radio"
                        name="notes-scope"
                        className="visually-hidden"
                        checked={scope === value}
                        onChange={() => setScope(value)}
                      />
                      {t(SCOPE_LABEL[value])}
                    </label>
                  ))}
                </div>

                {notesState.status === "loading" && (
                  <div className="card empty-card" aria-busy="true">
                    <p>{t("notes-loading")}</p>
                  </div>
                )}
                {notesState.status === "error" && (
                  <div className="card empty-card notes-error">
                    <p role="alert">{t("notes-load-failed")}</p>
                    <button
                      type="button"
                      className="btn"
                      onClick={() => setNotesReload((n) => n + 1)}
                    >
                      {t("notes-retry")}
                    </button>
                  </div>
                )}
                {notesState.status === "ready" && (
                  <>
                    {notesState.items.length === 0 ? (
                      <div className="card empty-card notes-empty">
                        <p>{t("notes-no-thoughts")}</p>
                      </div>
                    ) : (
                      <div className="notes-list">
                        {notesState.items.map((note) => {
                          const name = note.is_mine
                            ? t("notes-mine")
                            : personName(note.author.first_name, note.author.last_name) ||
                              note.author.first_name;
                          return (
                            <article
                              key={note.id}
                              className={
                                note.is_mine ? "card note-card mine" : "card note-card"
                              }
                            >
                              <div className="note-head">
                                <span className="av av-sm" aria-hidden="true">
                                  {initial(personName(note.author.first_name, note.author.last_name) || note.author.first_name)}
                                </span>
                                <b className="note-author">{name}</b>
                                {note.is_private && (
                                  <span className="note-private-badge">
                                    {t("notes-private")}
                                  </span>
                                )}
                                <span className="note-anchor">
                                  {anchorLabel(note)}
                                </span>
                              </div>
                              <p className="note-body">{note.body}</p>
                              {note.is_mine && (
                                <div className="note-actions">
                                  <button
                                    type="button"
                                    className="note-action"
                                    aria-label={t("notes-edit-aria")}
                                    onClick={() =>
                                      setEditor({ mode: "edit", note })
                                    }
                                  >
                                    ✎ {t("notes-edit")}
                                  </button>
                                  <button
                                    type="button"
                                    className="note-action delete"
                                    aria-label={t("notes-delete-aria")}
                                    onClick={() => setDeleting(note)}
                                  >
                                    {t("notes-delete")}
                                  </button>
                                </div>
                              )}
                            </article>
                          );
                        })}
                      </div>
                    )}
                    {locked && locked.count > 0 && (
                      <div className="locked-block">
                        <b>{t("notes-locked-title")}</b>
                        <small>{lockedLabel(locked)}</small>
                      </div>
                    )}
                  </>
                )}
              </>
            )}
            {contexts.data.history.length > 0 && (
              <button
                type="button"
                className="btn soft notes-history-button"
                onClick={() => setView("history")}
              >
                {t("notes-history-open")}
              </button>
            )}
          </>
        )}
      </div>

      {pickerOpen && contexts.status === "ready" && (
        <BookPicker
          contexts={contexts.data}
          selectedId={selectedBook?.id ?? null}
          onPick={(book) => pickBook(book)}
          onClose={() => setPickerOpen(false)}
        />
      )}
      {editor && selectedBook && (
        <NoteEditor
          key={editor.mode === "edit" ? `edit-${editor.note.id}` : `add-${selectedBook.id}`}
          book={selectedBook}
          note={editor.mode === "edit" ? editor.note : undefined}
          onClose={() => setEditor(null)}
          onSaved={() => {
            setEditor(null);
            refreshThoughts();
          }}
        />
      )}
      {deleting && (
        <DeleteNoteSheet
          note={deleting}
          onClose={() => setDeleting(null)}
          onDeleted={() => {
            setDeleting(null);
            refreshThoughts();
          }}
        />
      )}
    </main>
  );
}

function BookPicker({
  contexts,
  selectedId,
  onPick,
  onClose,
}: {
  contexts: Contexts;
  selectedId: number | null;
  onPick: (book: Book) => void;
  onClose: () => void;
}) {
  const t = useT();
  const currentIds = new Set(contexts.current.map((entry) => entry.book.id));
  const shelf = contexts.shelf.filter((entry) => !currentIds.has(entry.book.id));
  const empty = contexts.current.length === 0 && shelf.length === 0;

  return (
    <div
      className="sheet-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <div
        className="sheet notes-picker"
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="notes-picker-title"
        autoFocus
      >
        <div className="sheet-head">
          <h2 id="notes-picker-title">{t("notes-picker-title")}</h2>
          <button
            type="button"
            className="sheet-close"
            aria-label={t("notes-picker-close")}
            onClick={onClose}
          >
            ✕
          </button>
        </div>
        {empty && <p className="hint">{t("notes-no-thoughts")}</p>}
        {contexts.current.length > 0 && (
          <>
            <span className="label">{t("notes-current-section")}</span>
            <div className="card notes-picker-list">
              {contexts.current.map((entry) => {
                const { book, reading } = entry;
                return (
                  <button
                    key={book.id}
                    type="button"
                    className="notes-book-row"
                    aria-current={selectedId === book.id ? "true" : undefined}
                    onClick={() => onPick(book)}
                  >
                    <Cover
                      bookId={book.id}
                      hasCover={book.has_cover}
                      title={book.title}
                    />
                    <span className="lrow-text">
                      <b>{book.title}</b>
                      {book.author && <small>{book.author}</small>}
                      {reading.group_label && (
                        <small>
                          {t("reading-group", { group: reading.group_label })}
                        </small>
                      )}
                    </span>
                    <span className="ch" aria-hidden="true">
                      ›
                    </span>
                  </button>
                );
              })}
            </div>
          </>
        )}
        {shelf.length > 0 && (
          <>
            <span className="label">{t("notes-shelf-section")}</span>
            <div className="card notes-picker-list">
              {shelf.map((entry) => {
                const { book, status } = entry;
                return (
                  <button
                    key={book.id}
                    type="button"
                    className="notes-book-row"
                    aria-current={selectedId === book.id ? "true" : undefined}
                    onClick={() => onPick(book)}
                  >
                    <Cover
                      bookId={book.id}
                      hasCover={book.has_cover}
                      title={book.title}
                    />
                    <span className="lrow-text">
                      <b>{book.title}</b>
                      {book.author && <small>{book.author}</small>}
                    </span>
                    <span className="note-shelf-status">
                      {t(SHELF_STATUS_LABEL[status])}
                    </span>
                  </button>
                );
              })}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
