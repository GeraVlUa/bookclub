import { useState, type FormEvent } from "react";
import { useT } from "../i18n";
import { useSession, type CreateClubResult, type SessionValue } from "../session";

type ChooserSession = Extract<SessionValue, { status: "chooser" }>;

function defaultTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

function errorMessageId(result: Extract<CreateClubResult, { ok: false }>): string {
  if (result.status === 403) return "club-create-error-forbidden";
  if (result.status === 422) return "club-create-error-invalid";
  return "club-create-error-generic";
}

/**
 * Creating a club: name, the club's language and its time zone. The creator enters it as its
 * admin; the invite link and group linking live in the club's settings afterwards.
 */
export function ClubCreate({
  createClub,
  onBack,
}: {
  createClub: ChooserSession["createClub"];
  onBack: () => void;
}) {
  const t = useT();
  const { locale } = useSession();
  const [title, setTitle] = useState("");
  const [clubLocale, setClubLocale] = useState<"en" | "uk">(locale === "uk" ? "uk" : "en");
  const [timezone, setTimezone] = useState(defaultTimezone);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canSubmit = !busy && title.trim() !== "" && timezone.trim() !== "";

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      const result = await createClub({
        title: title.trim(),
        locale: clubLocale,
        timezone: timezone.trim(),
      });
      if (!result.ok) setError(t(errorMessageId(result)));
    } catch {
      setError(t("club-create-error-generic"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="club-create">
      <header className="nav">
        <button type="button" className="back" onClick={onBack} aria-label={t("club-create-back")}>
          ‹
        </button>
        <h1>{t("club-create-title")}</h1>
      </header>
      <form className="body" onSubmit={submit}>
        <label className="stack">
          <span className="label">{t("club-create-name")}</span>
          <input
            className="field"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder={t("club-create-name-placeholder")}
          />
        </label>

        <span className="label">{t("club-create-language")}</span>
        <div className="seg" role="radiogroup" aria-label={t("club-create-language")}>
          <label className={clubLocale === "en" ? "on" : ""}>
            <input
              type="radio"
              name="club-locale"
              className="visually-hidden"
              checked={clubLocale === "en"}
              onChange={() => setClubLocale("en")}
            />
            {t("language-en")}
          </label>
          <label className={clubLocale === "uk" ? "on" : ""}>
            <input
              type="radio"
              name="club-locale"
              className="visually-hidden"
              checked={clubLocale === "uk"}
              onChange={() => setClubLocale("uk")}
            />
            {t("language-uk")}
          </label>
        </div>

        <label className="stack group-label">
          <span className="label">{t("club-create-timezone")}</span>
          <input
            className="field"
            value={timezone}
            onChange={(event) => setTimezone(event.target.value)}
            autoComplete="off"
            spellCheck={false}
          />
        </label>
        <p className="hint">{t("club-create-timezone-hint")}</p>

        {error && (
          <p className="hint problem" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="cta" disabled={!canSubmit}>
          {busy ? t("club-create-submitting") : t("club-create-submit")}
        </button>
      </form>
    </main>
  );
}
