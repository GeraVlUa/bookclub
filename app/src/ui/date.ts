import { format, parseISO } from "date-fns";
import { enUS, uk, type Locale } from "date-fns/locale";

/** The one date library setup for every UI field and date label: date-fns with en/uk. */
export function dateLocale(locale: string): Locale {
  return locale.startsWith("ua") ? uk : enUS;
}

/** Format a plain `YYYY-MM-DD` day without applying any time zone. */
export function formatPlainDay(locale: string, iso: string, style: "long" | "short" = "long"): string {
  const day = parseISO(iso);
  if (Number.isNaN(day.getTime())) return iso;
  const ukrainian = locale.startsWith("ua");
  const pattern =
    style === "long"
      ? ukrainian
        ? "d MMM yyyy"
        : "MMM d, yyyy"
      : ukrainian
        ? "d MMM"
        : "MMM d";
  return format(day, pattern, { locale: dateLocale(locale) });
}

export function formatMonthName(locale: string, month: number): string {
  return format(new Date(2000, month - 1, 1, 12), "LLLL", { locale: dateLocale(locale) });
}

/** Format an instant as a wall-clock date and time in the member's display zone. */
export function formatInstantInZone(
  locale: string,
  iso: string,
  timeZone: string | null | undefined,
): string {
  const instant = new Date(iso);
  if (Number.isNaN(instant.getTime())) return iso;
  let wall = instant;
  if (timeZone) {
    try {
      const parts = new Intl.DateTimeFormat("en-US", {
        timeZone,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hourCycle: "h23",
      }).formatToParts(instant);
      const part = (type: string) => Number(parts.find((item) => item.type === type)?.value ?? 0);
      wall = new Date(
        part("year"),
        part("month") - 1,
        part("day"),
        part("hour"),
        part("minute"),
        part("second"),
        12,
      );
    } catch {
      wall = instant;
    }
  }
  const pattern = locale.startsWith("ua") ? "d MMM, HH:mm" : "MMM d, HH:mm";
  return format(wall, pattern, { locale: dateLocale(locale) });
}

/** Format a number with the app locale's grouping and decimal separator. */
export function formatNumber(locale: string, value: number): string {
  return new Intl.NumberFormat(locale.startsWith("ua") ? "uk-UA" : "en-US").format(value);
}
