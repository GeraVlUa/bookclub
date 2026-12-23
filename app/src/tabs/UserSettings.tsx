import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import { useT } from "../i18n";
import { useSession } from "../session";
import { useTimezones } from "../ui/useTimezones";

function saveErrorMessageId(status: number | undefined): string {
  if (status === 422) return "user-settings-save-invalid";
  return "user-settings-save-generic";
}

/**
 * The caller's own preferences: display name, app language and time zone. They are global
 * across clubs; the club's own language and zone stay in its admin settings.
 */
export function UserSettings({ onBack }: { onBack: () => void }) {
  const t = useT();
  const session = useSession();
  const zones = useTimezones();
  const user = session.status === "ready" ? session.user : null;
  const club = session.status === "ready" ? session.club : null;
  const [displayName, setDisplayName] = useState(user?.display_name ?? user?.first_name ?? "");
  const [locale, setLocale] = useState<"en" | "ua">(
    session.status === "ready" && session.locale === "ua" ? "ua" : "en",
  );
  const [timezone, setTimezone] = useState(
    session.status === "ready" ? session.timezone : "UTC",
  );
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  if (!user || !club || session.status !== "ready") return null;

  const options = zones.includes(timezone) ? zones : [timezone, ...zones];

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving || session.status !== "ready") return;
    setSaving(true);
    setSaved(false);
    setSaveError(null);
    try {
      const { data, response } = await api.patch("/api/users/me/settings", {
        body: { display_name: displayName.trim(), locale, timezone },
      });
      if (!data) {
        setSaveError(t(saveErrorMessageId(response.status)));
        return;
      }
      session.applySettings(data);
      setDisplayName(data.display_name);
      setSaved(true);
    } catch {
      setSaveError(t("user-settings-save-generic"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="user-settings">
      <header className="nav">
        <button type="button" className="back" onClick={onBack} aria-label={t("user-settings-back")}>
          ‹
        </button>
        <h1>{t("user-settings-title")}</h1>
      </header>
      <div className="body">
        <form onSubmit={save}>
          <label className="stack">
            <span className="label">{t("user-settings-display-name")}</span>
            <input
              className="field"
              value={displayName}
              onChange={(event) => {
                setDisplayName(event.target.value);
                setSaved(false);
              }}
              placeholder={user.first_name}
              autoComplete="nickname"
            />
          </label>
          <p className="hint">{t("user-settings-display-name-hint")}</p>

          <span className="label group-label">{t("user-settings-language")}</span>
          <div className="seg" role="radiogroup" aria-label={t("user-settings-language")}>
            <label className={locale === "en" ? "on" : ""}>
              <input
                type="radio"
                name="user-locale"
                className="visually-hidden"
                checked={locale === "en"}
                onChange={() => {
                  setLocale("en");
                  setSaved(false);
                }}
              />
              {t("language-en")}
            </label>
            <label className={locale === "ua" ? "on" : ""}>
              <input
                type="radio"
                name="user-locale"
                className="visually-hidden"
                checked={locale === "ua"}
                onChange={() => {
                  setLocale("ua");
                  setSaved(false);
                }}
              />
              {t("language-ua")}
            </label>
          </div>

          <label className="stack group-label">
            <span className="label">{t("user-settings-timezone")}</span>
            <select
              className="field"
              value={timezone}
              onChange={(event) => {
                setTimezone(event.target.value);
                setSaved(false);
              }}
            >
              {options.map((zone) => (
                <option key={zone} value={zone}>
                  {zone}
                </option>
              ))}
            </select>
          </label>

          {saveError && (
            <p className="hint problem" role="alert">
              {saveError}
            </p>
          )}
          <button type="submit" className="cta" disabled={saving}>
            {saving ? t("user-settings-saving") : t("user-settings-save")}
          </button>
          {saved && (
            <p className="hint ok" role="status">
              {t("user-settings-saved")}
            </p>
          )}
        </form>

        <span className="label">{t("user-settings-club")}</span>
        <div className="card pad">
          <p>{t("user-settings-change-club-hint")}</p>
          <button type="button" className="btn soft" onClick={() => session.openChooser()}>
            {t("user-settings-change-club")}
          </button>
        </div>
      </div>
    </main>
  );
}
