import { useEffect, useId, useRef, useState } from "react";
import { useT } from "../i18n";

export type Unit = "page" | "percent";

/** Why a save did not happen, as the screen above decided from the server's status. */
export type SaveFailure = "closed" | "missing" | "generic";

// Literal ids, so the strings can be found by searching for them.
export const FAILURE_TEXT: Record<SaveFailure, string> = {
  closed: "reading-error-closed",
  missing: "reading-error-missing",
  generic: "reading-error-generic",
};

/** Suggestions are the next few steps forward: tapping one is the whole entry. */
const PAGE_STEPS = [10, 25, 50];
const PERCENT_STOPS = [25, 50, 75, 100];

function suggestions(unit: Unit, pages: number | null, from: number): number[] {
  if (unit === "percent") return PERCENT_STOPS.filter((stop) => stop > from);
  const last = pages ?? 0;
  const next = PAGE_STEPS.map((step) => Math.min(from + step, last));
  return [...new Set([...next, last])].filter((page) => page > from).sort((a, b) => a - b);
}

/**
 * Where she is in a book, entered in two taps: open the sheet, tap a suggestion. Or type a
 * number and confirm. A book with a page count is entered in pages; one without (an audiobook, an
 * unpaginated e-book) in percent, because the server refuses a page it cannot place.
 *
 * `onSave` reports the outcome; the sheet closes itself only on success, so a failed save leaves
 * her number where it is.
 */
export function ProgressSheet({
  pages,
  currentPage,
  currentPct,
  onSave,
  onClose,
}: {
  pages: number | null;
  currentPage: number | null;
  currentPct: number;
  onSave: (value: number, unit: Unit) => Promise<SaveFailure | null>;
  onClose: () => void;
}) {
  const t = useT();
  const titleId = useId();
  const inputId = useId();
  const unit: Unit = pages === null ? "percent" : "page";
  const max = pages ?? 100;
  const from = unit === "page" ? (currentPage ?? 0) : Math.floor(currentPct);

  const [typed, setTyped] = useState("");
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState<SaveFailure | null>(null);
  const sheetRef = useRef<HTMLDivElement>(null);
  // Focus the sheet, not the field. A focused field opens the keyboard at once, and on iOS the
  // keyboard covers this fixed sheet whole, suggestion chips included, which are the point of
  // the two-tap design. Focus on the container still lets Escape and a screen reader work; the
  // keyboard opens only when she taps the field.
  useEffect(() => {
    sheetRef.current?.focus();
  }, []);
  const busy = useRef(false); // state lags a double tap by a render; this does not
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const value = /^\d+$/.test(typed) ? Number(typed) : NaN;
  const valid = value >= 1 && value <= max;
  const showInvalid = typed !== "" && !valid;

  async function save(chosen: number) {
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    setFailure(null);
    let outcome: SaveFailure | null;
    try {
      outcome = await onSave(chosen, unit);
    } catch {
      outcome = "generic";
    }
    busy.current = false;
    if (!mounted.current) return;
    setSaving(false);
    if (outcome) setFailure(outcome);
  }

  return (
    <div
      className="sheet-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
      }}
    >
      <div className="sheet" ref={sheetRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="sheet-head">
          <h2 id={titleId}>{t(unit === "page" ? "reading-sheet-title-page" : "reading-sheet-title-percent")}</h2>
          <button type="button" className="sheet-close" aria-label={t("reading-sheet-close")} onClick={onClose}>
            ✕
          </button>
        </div>
        <div className="sheet-chips">
          {suggestions(unit, pages, from).map((n) => (
            <button key={n} type="button" className="chip" disabled={saving} onClick={() => void save(n)}>
              {unit === "page" ? n : t("reading-percent", { pct: n })}
            </button>
          ))}
        </div>
        <label className="label" htmlFor={inputId}>
          {t(unit === "page" ? "reading-sheet-page-label" : "reading-sheet-percent-label")}
        </label>
        <input
          id={inputId}
          className="field"
          type="number"
          inputMode="numeric"
          min={1}
          max={max}
          step={1}
          value={typed}
          aria-invalid={showInvalid}
          onChange={(e) => setTyped(e.target.value)}
        />
        {showInvalid && (
          <p className="hint problem">
            {unit === "page"
              ? t("reading-sheet-invalid-page", { pages: max })
              : t("reading-sheet-invalid-percent")}
          </p>
        )}
        {failure && (
          <p className="hint problem" role="alert">
            {t(FAILURE_TEXT[failure])}
          </p>
        )}
        <button type="button" className="cta" disabled={!valid || saving} onClick={() => void save(value)}>
          {t(saving ? "reading-sheet-saving" : "reading-sheet-save")}
        </button>
      </div>
    </div>
  );
}
