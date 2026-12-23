import { addMonths, format } from "date-fns";
import { enUS, uk as ukLocale } from "date-fns/locale";
import { useEffect, useId, useRef, useState } from "react";
import { DayPicker } from "react-day-picker";
import "react-day-picker/style.css";
import { useT } from "../i18n";
import { useSession } from "../session";

/** A plain calendar day string, `YYYY-MM-DD`, with no time zone attached to it. */
function formatIso(day: Date): string {
  const year = String(day.getFullYear()).padStart(4, "0");
  const month = String(day.getMonth() + 1).padStart(2, "0");
  const date = String(day.getDate()).padStart(2, "0");
  return `${year}-${month}-${date}`;
}

/** Parse `YYYY-MM-DD` at local noon so no daylight-saving transition can move it a day. */
function parseIso(value: string): Date | undefined {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return undefined;
  const [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  const date = new Date(year, month - 1, day, 12);
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) {
    return undefined;
  }
  return date;
}

function useDateLocale() {
  const { locale } = useSession();
  return locale.startsWith("uk") ? ukLocale : enUS;
}

export type DateFieldProps = {
  /** Accessible name of the trigger and dialog. */
  label: string;
  /** `YYYY-MM-DD` or an empty string for "not set". */
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  clearable?: boolean;
};

/**
 * A date field: a trigger that opens a bottom-sheet calendar in the app's own style.
 * It works with plain `YYYY-MM-DD` strings and never goes through `Date.toISOString()`, so a
 * picked day is exactly the day she tapped whatever zone the phone or club is in.
 */
export function DateField({
  label,
  value,
  onChange,
  placeholder,
  clearable = true,
}: DateFieldProps) {
  const t = useT();
  const { locale } = useSession();
  const dateLocale = useDateLocale();
  const [open, setOpen] = useState(false);
  const [month, setMonth] = useState<Date>(() => startOfMonth(parseIso(value) ?? new Date()));
  const sheetRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const selected = parseIso(value);

  useEffect(() => {
    if (!open) return;
    setMonth(startOfMonth(parseIso(value) ?? new Date()));
    sheetRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  function pick(day: Date) {
    onChange(formatIso(day));
    setOpen(false);
  }

  function display(value: string): string {
    const day = parseIso(value);
    return day ? format(day, "d MMM yyyy", { locale: dateLocale }) : "";
  }

  return (
    <>
      <button
        type="button"
        className={value ? "field date-trigger" : "field date-trigger empty"}
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(true)}
      >
        {display(value) || placeholder || t("date-picker-placeholder")}
      </button>
      {open && (
        <div
          className="sheet-backdrop"
          onClick={(event) => {
            if (event.target === event.currentTarget) setOpen(false);
          }}
        >
          <div
            className="sheet date-sheet"
            ref={sheetRef}
            tabIndex={-1}
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
          >
            <div className="sheet-head">
              <h2 id={titleId}>{label}</h2>
              <button
                type="button"
                className="sheet-close"
                aria-label={t("date-picker-close")}
                onClick={() => setOpen(false)}
              >
                ✕
              </button>
            </div>
            <div className="date-head">
              <button
                type="button"
                className="date-nav"
                aria-label={t("date-picker-previous-month")}
                onClick={() => setMonth((current) => addMonths(current, -1))}
              >
                ‹
              </button>
              <b className="date-month" data-year-month={`${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}`}>
                {format(month, "LLLL yyyy", { locale: dateLocale })}
              </b>
              <button
                type="button"
                className="date-nav"
                aria-label={t("date-picker-next-month")}
                onClick={() => setMonth((current) => addMonths(current, 1))}
              >
                ›
              </button>
            </div>
            <DayPicker
              mode="single"
              month={month}
              onMonthChange={(next) => setMonth(startOfMonth(next))}
              selected={selected}
              onSelect={(day) => {
                if (day) pick(day);
                else setOpen(false);
              }}
              locale={dateLocale}
              weekStartsOn={1}
              hideNavigation
              components={{ MonthCaption: () => <></> }}
            />
            <div className="date-actions">
              <button
                type="button"
                className="btn soft"
                onClick={() => pick(new Date())}
              >
                {t("date-picker-today")}
              </button>
              {clearable && (
                <button
                  type="button"
                  className="btn soft"
                  onClick={() => {
                    onChange("");
                    setOpen(false);
                  }}
                >
                  {t("date-picker-clear")}
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function startOfMonth(day: Date): Date {
  return new Date(day.getFullYear(), day.getMonth(), 1, 12);
}

export type TimeFieldProps = {
  label: string;
  /** `HH:MM` or an empty string for "not set". */
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  clearable?: boolean;
};

const HOURS = Array.from({ length: 24 }, (_, n) => String(n).padStart(2, "0"));
const MINUTES = Array.from({ length: 60 }, (_, n) => String(n).padStart(2, "0"));

/** A plain `HH:MM` time field with a bottom-sheet hour/minute picker. No zone is applied. */
export function TimeField({
  label,
  value,
  onChange,
  placeholder,
  clearable = true,
}: TimeFieldProps) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [hour, setHour] = useState("18");
  const [minute, setMinute] = useState("00");
  const sheetRef = useRef<HTMLDivElement>(null);
  const titleId = useId();

  useEffect(() => {
    if (!open) return;
    const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(value);
    setHour(match ? match[1] : "18");
    setMinute(match ? match[2] : "00");
    sheetRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <button
        type="button"
        className={value ? "field date-trigger" : "field date-trigger empty"}
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(true)}
      >
        {value || placeholder || t("time-picker-placeholder")}
      </button>
      {open && (
        <div
          className="sheet-backdrop"
          onClick={(event) => {
            if (event.target === event.currentTarget) setOpen(false);
          }}
        >
          <div
            className="sheet date-sheet"
            ref={sheetRef}
            tabIndex={-1}
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
          >
            <div className="sheet-head">
              <h2 id={titleId}>{label}</h2>
              <button
                type="button"
                className="sheet-close"
                aria-label={t("date-picker-close")}
                onClick={() => setOpen(false)}
              >
                ✕
              </button>
            </div>
            <div className="time-picker">
              <label className="stack">
                <span className="label">{t("time-picker-hour")}</span>
                <select className="field" value={hour} onChange={(e) => setHour(e.target.value)}>
                  {HOURS.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </select>
              </label>
              <label className="stack">
                <span className="label">{t("time-picker-minute")}</span>
                <select className="field" value={minute} onChange={(e) => setMinute(e.target.value)}>
                  {MINUTES.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="date-actions">
              <button
                type="button"
                className="btn"
                onClick={() => {
                  onChange(`${hour}:${minute}`);
                  setOpen(false);
                }}
              >
                {t("time-picker-done")}
              </button>
              {clearable && (
                <button
                  type="button"
                  className="btn soft"
                  onClick={() => {
                    onChange("");
                    setOpen(false);
                  }}
                >
                  {t("date-picker-clear")}
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}

export type DateTimeFieldProps = {
  dateLabel: string;
  timeLabel: string;
  date: string;
  time: string;
  onDateChange: (value: string) => void;
  onTimeChange: (value: string) => void;
};

/** A date and a time side by side, each with its own bottom sheet. */
export function DateTimeField({
  dateLabel,
  timeLabel,
  date,
  time,
  onDateChange,
  onTimeChange,
}: DateTimeFieldProps) {
  return (
    <div className="two">
      <DateField label={dateLabel} value={date} onChange={onDateChange} />
      <TimeField label={timeLabel} value={time} onChange={onTimeChange} />
    </div>
  );
}
