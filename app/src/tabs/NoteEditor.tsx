import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { components } from "../api/types";
import { useT } from "../i18n";

type Book = components["schemas"]["BookOut"];
type Note = components["schemas"]["NoteOut"];
type Unit = Note["anchor"]["unit"];

function serverDetail(error: unknown): string {
  const detail = (error as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => (item as { msg?: unknown })?.msg)
      .filter((msg): msg is string => typeof msg === "string")
      .join("; ");
  }
  return "";
}

function refusalMessageId(status: number | undefined, detail = ""): string {
  if (status === 400) return "notes-error-no-pages";
  if (status === 404) return "notes-error-missing";
  if (status === 422) {
    if (detail.toLowerCase().includes("no page count")) return "notes-error-no-pages";
    return "notes-error-invalid";
  }
  return "notes-error-generic";
}

function anchorText(note: Note): string {
  if (note.anchor.unit === "page") return String(Math.trunc(Number(note.anchor.value)));
  return note.anchor.value.replace(/0+$/, "").replace(/\.$/, "") || "0";
}

type ParsedAnchor =
  | { ok: true; value: string }
  | { ok: false; messageId: string | null };

function parseAnchor(unit: Unit, typed: string, pages: number | null | undefined): ParsedAnchor {
  const text = typed.trim().replace(",", ".");
  if (text === "") return { ok: false, messageId: null };
  if (unit === "page") {
    if (pages === null || pages === undefined) {
      return { ok: false, messageId: "notes-field-page-nopages" };
    }
    if (!/^\d+$/.test(text)) {
      return { ok: false, messageId: "notes-field-page-invalid" };
    }
    const value = Number(text);
    if (value < 1 || value > pages) {
      return { ok: false, messageId: "notes-field-page-invalid" };
    }
    return { ok: true, value: String(value) };
  }
  if (!/^\d+(?:\.\d{1,2})?$/.test(text)) {
    return { ok: false, messageId: "notes-field-percent-invalid" };
  }
  const value = Number(text);
  if (value < 0 || value > 100) {
    return { ok: false, messageId: "notes-field-percent-invalid" };
  }
  return { ok: true, value: text };
}

/** Add or edit one thought: anchor (page or percent), text, and whether it is private. */
export function NoteEditor({
  book,
  note,
  onClose,
  onSaved,
}: {
  book: Book;
  /** The thought being changed; omitted for a new thought. */
  note?: Note;
  onClose: () => void;
  onSaved: () => void;
}) {
  const t = useT();
  const titleId = useId();
  const sheetRef = useRef<HTMLDivElement>(null);
  const pageInputId = useId();
  const percentInputId = useId();
  const bodyInputId = useId();

  const pages = book.pages ?? null;
  const initialUnit: Unit = note
    ? note.anchor.unit
    : pages !== null
      ? "page"
      : "percent";
  const initialTypography = note ? anchorText(note) : "";
  const [unit, setUnit] = useState<Unit>(initialUnit);
  const [typed, setTyped] = useState(initialTypography);
  const [body, setBody] = useState(note?.body ?? "");
  const [isPrivate, setIsPrivate] = useState(note?.is_private ?? false);
  const [showErrors, setShowErrors] = useState(false);
  const [pending, setPending] = useState(false);
  const [errorId, setErrorId] = useState<string | null>(null);

  useEffect(() => {
    sheetRef.current?.focus();
  }, []);

  const parsed = parseAnchor(unit, typed, pages);
  const bodyValid = body.trim() !== "";
  const anchorError = !parsed.ok
    ? parsed.messageId ??
      (showErrors
        ? unit === "page"
          ? pages === null
            ? "notes-field-page-nopages"
            : "notes-field-page-invalid"
          : "notes-field-percent-invalid"
        : null)
    : null;
  const showBodyError = showErrors && !bodyValid;
  const anchorDirty =
    note !== undefined &&
    parsed.ok &&
    (unit !== note.anchor.unit || Number(parsed.value) !== Number(note.anchor.value));

  async function save(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    setShowErrors(true);
    if (!parsed.ok || !bodyValid) return;
    setPending(true);
    setErrorId(null);
    try {
      if (!note) {
        const { data, response, error } = await api.post("/api/books/{book_id}/notes", {
          params: { path: { book_id: book.id } },
          body: {
            unit,
            value: parsed.value,
            body: body.trim(),
            is_private: isPrivate,
          },
        });
        if (!data) {
          setErrorId(refusalMessageId(response.status, serverDetail(error)));
          return;
        }
      } else {
        const { data, response, error } = await api.patch("/api/notes/{note_id}", {
          params: { path: { note_id: note.id } },
          body: {
            body: body.trim(),
            is_private: isPrivate,
            ...(anchorDirty ? { unit, value: parsed.value } : {}),
          },
        });
        if (!data) {
          setErrorId(refusalMessageId(response.status, serverDetail(error)));
          return;
        }
      }
      onSaved();
    } catch {
      setErrorId("notes-error-generic");
    } finally {
      setPending(false);
    }
  }

  function chooseUnit(next: Unit) {
    setUnit(next);
    setTyped("");
    setShowErrors(false);
    setErrorId(null);
  }

  return (
    <div
      className="sheet-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget && !pending) onClose();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && !pending) onClose();
      }}
    >
      <div
        className="sheet note-editor"
        ref={sheetRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <div className="sheet-head">
          <h2 id={titleId}>
            {t(note ? "notes-editor-edit-title" : "notes-editor-add-title")}
          </h2>
          <button
            type="button"
            className="sheet-close"
            aria-label={t("notes-editor-close")}
            disabled={pending}
            onClick={onClose}
          >
            ✕
          </button>
        </div>

        <form onSubmit={(event) => void save(event)} noValidate>
          <span className="label" id={`${titleId}-unit`}>
            {t("notes-unit-label")}
          </span>
          <div
            className="seg note-unit"
            role="radiogroup"
            aria-labelledby={`${titleId}-unit`}
          >
            <label className={unit === "page" ? "on" : ""}>
              <input
                type="radio"
                name="note-unit"
                className="visually-hidden"
                checked={unit === "page"}
                disabled={pages === null}
                onChange={() => chooseUnit("page")}
              />
              {t("notes-unit-page")}
            </label>
            <label className={unit === "percent" ? "on" : ""}>
              <input
                type="radio"
                name="note-unit"
                className="visually-hidden"
                checked={unit === "percent"}
                onChange={() => chooseUnit("percent")}
              />
              {t("notes-unit-percent")}
            </label>
          </div>

          <label className="stack note-field" htmlFor={unit === "page" ? pageInputId : percentInputId}>
            <span className="label">
              {t(unit === "page" ? "notes-field-page" : "notes-field-percent")}
            </span>
            <input
              id={unit === "page" ? pageInputId : percentInputId}
              className="field"
              type="text"
              inputMode="decimal"
              value={typed}
              placeholder={t(
                unit === "page"
                  ? "notes-field-page-placeholder"
                  : "notes-field-percent-placeholder",
              )}
              aria-invalid={anchorError !== null}
              onChange={(event) => setTyped(event.target.value)}
            />
          </label>
          {anchorError && (
            <p className="hint problem" role="alert">
              {t(anchorError, { pages: pages ?? 0 })}
            </p>
          )}

          <label className="stack note-field" htmlFor={bodyInputId}>
            <span className="label">{t("notes-body-label")}</span>
            <textarea
              id={bodyInputId}
              className="field note-textarea"
              rows={4}
              maxLength={4000}
              value={body}
              placeholder={t("notes-body-placeholder")}
              aria-invalid={showBodyError}
              onChange={(event) => setBody(event.target.value)}
            />
          </label>
          {showBodyError && (
            <p className="hint problem" role="alert">
              {t("notes-body-invalid")}
            </p>
          )}

          <label className="note-private-toggle">
            <input
              type="checkbox"
              checked={isPrivate}
              onChange={(event) => setIsPrivate(event.target.checked)}
            />
            <span>
              <b>{t("notes-private-label")}</b>
              <small>{t("notes-private-hint")}</small>
            </span>
          </label>

          {errorId && (
            <p className="hint problem" role="alert">
              {t(errorId)}
            </p>
          )}

          <button
            type="submit"
            className="cta"
            disabled={pending}
          >
            {t(pending ? "notes-saving" : "notes-save")}
          </button>
        </form>
      </div>
    </div>
  );
}

/** Confirmation before deleting a thought. */
export function DeleteNoteSheet({
  note,
  onClose,
  onDeleted,
}: {
  note: Note;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const t = useT();
  const titleId = useId();
  const sheetRef = useRef<HTMLDivElement>(null);
  const [pending, setPending] = useState(false);
  const [errorId, setErrorId] = useState<string | null>(null);

  useEffect(() => {
    sheetRef.current?.focus();
  }, []);

  async function remove() {
    if (pending) return;
    setPending(true);
    setErrorId(null);
    try {
      const { response, error } = await api.del("/api/notes/{note_id}", {
        params: { path: { note_id: note.id } },
      });
      if (!response.ok) {
        setErrorId(refusalMessageId(response.status, serverDetail(error)));
        return;
      }
      onDeleted();
    } catch {
      setErrorId("notes-error-generic");
    } finally {
      setPending(false);
    }
  }

  return (
    <div
      className="sheet-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget && !pending) onClose();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && !pending) onClose();
      }}
    >
      <div
        className="sheet note-delete"
        ref={sheetRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <div className="sheet-head">
          <h2 id={titleId}>{t("notes-delete-confirm")}</h2>
          <button
            type="button"
            className="sheet-close"
            aria-label={t("notes-editor-close")}
            disabled={pending}
            onClick={onClose}
          >
            ✕
          </button>
        </div>
        <p className="hint">{t("notes-delete-confirm-hint")}</p>
        {errorId && (
          <p className="hint problem" role="alert">
            {t(errorId)}
          </p>
        )}
        <div className="note-delete-actions">
          <button type="button" className="btn soft" disabled={pending} onClick={onClose}>
            {t("notes-delete-cancel")}
          </button>
          <button
            type="button"
            className="btn"
            disabled={pending}
            onClick={() => void remove()}
          >
            {t(pending ? "notes-deleting" : "notes-delete-confirm-action")}
          </button>
        </div>
      </div>
    </div>
  );
}
