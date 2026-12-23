import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { components } from "../api/types";
import { useT } from "../i18n";
import { useTimezones } from "../ui/useTimezones";
import { ClubLinkGroup, linkErrorMessageId } from "./ClubLinkGroup";

type ClubSettingsData = components["schemas"]["ClubSettingsOut"];

function saveErrorMessageId(status: number | undefined): string {
  if (status === 403) return "club-settings-save-forbidden";
  if (status === 422) return "club-settings-save-invalid";
  return "club-settings-save-generic";
}

/**
 * The admin's club screen: details (name, language, time zone), the invite link, and the
 * Telegram group the club is linked to (or the way to link one). Everything the server returns
 * is shown as it is; only the interface strings are translated.
 */
export function ClubSettings({ onBack }: { onBack: () => void }) {
  const t = useT();
  const zones = useTimezones();
  const [settings, setSettings] = useState<ClubSettingsData | null>(null);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);

  const [title, setTitle] = useState("");
  const [clubLocale, setClubLocale] = useState<"en" | "uk">("en");
  const [timezone, setTimezone] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [copied, setCopied] = useState<"idle" | "copied" | "failed">("idle");
  const [unlinking, setUnlinking] = useState(false);
  const [linkError, setLinkError] = useState<string | null>(null);
  const [linkingGroup, setLinkingGroup] = useState(false);

  function apply(data: ClubSettingsData) {
    setSettings(data);
    setTitle(data.title);
    setClubLocale(data.locale === "uk" ? "uk" : "en");
    setTimezone(data.timezone);
  }

  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    void (async () => {
      try {
        const { data } = await api.get("/api/clubs/current");
        if (cancelled) return;
        if (!data) {
          setFailed(true);
          return;
        }
        apply(data);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reload]);

  if (linkingGroup) {
    return (
      <ClubLinkGroup
        onBack={() => setLinkingGroup(false)}
        onLinked={(updated) => {
          apply(updated);
          setLinkError(null);
          setLinkingGroup(false);
        }}
      />
    );
  }

  const options = timezone && !zones.includes(timezone) ? [timezone, ...zones] : zones;
  const canSave = !saving && title.trim() !== "" && timezone !== "";

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!canSave) return;
    setSaving(true);
    setSaved(false);
    setSaveError(null);
    try {
      const { data, response } = await api.patch("/api/clubs/current", {
        body: { title: title.trim(), locale: clubLocale, timezone },
      });
      if (!data) {
        setSaveError(t(saveErrorMessageId(response.status)));
        return;
      }
      apply(data);
      setSaved(true);
    } catch {
      setSaveError(t("club-settings-save-generic"));
    } finally {
      setSaving(false);
    }
  }

  async function copyInvite() {
    const link = settings?.invite_link;
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link);
      setCopied("copied");
    } catch {
      setCopied("failed");
    }
  }

  async function unlink() {
    setUnlinking(true);
    setLinkError(null);
    try {
      const { data, response } = await api.patch("/api/clubs/current/link", {
        body: { tg_chat_id: null },
      });
      if (!data) {
        setLinkError(t(linkErrorMessageId(response.status)));
        return;
      }
      apply(data);
    } catch {
      setLinkError(t("club-settings-group-link-failed"));
    } finally {
      setUnlinking(false);
    }
  }

  return (
    <main className="club-settings">
      <header className="nav">
        <button type="button" className="back" onClick={onBack} aria-label={t("club-settings-back")}>
          ‹
        </button>
        <h1>{t("club-settings-title")}</h1>
      </header>
      <div className="body">
        {failed ? (
          <>
            <p className="hint problem" role="alert">
              {t("club-settings-load-failed")}
            </p>
            <button type="button" className="btn" onClick={() => setReload((n) => n + 1)}>
              {t("session-retry")}
            </button>
          </>
        ) : settings === null ? (
          <p className="hint">{t("club-settings-loading")}</p>
        ) : (
          <>
            <form onSubmit={save}>
              <span className="label">{t("club-settings-details")}</span>
              <div className="card pad">
                <label className="stack">
                  <span className="visually-hidden">{t("club-settings-name")}</span>
                  <input
                    className="field"
                    value={title}
                    onChange={(event) => {
                      setTitle(event.target.value);
                      setSaved(false);
                    }}
                    placeholder={t("club-settings-name")}
                  />
                </label>
                <div className="seg" role="radiogroup" aria-label={t("club-settings-language")}>
                  <label className={clubLocale === "en" ? "on" : ""}>
                    <input
                      type="radio"
                      name="settings-locale"
                      className="visually-hidden"
                      checked={clubLocale === "en"}
                      onChange={() => {
                        setClubLocale("en");
                        setSaved(false);
                      }}
                    />
                    {t("language-en")}
                  </label>
                  <label className={clubLocale === "uk" ? "on" : ""}>
                    <input
                      type="radio"
                      name="settings-locale"
                      className="visually-hidden"
                      checked={clubLocale === "uk"}
                      onChange={() => {
                        setClubLocale("uk");
                        setSaved(false);
                      }}
                    />
                    {t("language-uk")}
                  </label>
                </div>
                <label className="stack group-label">
                  <span className="visually-hidden">{t("club-settings-timezone")}</span>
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
                <button type="submit" className="cta" disabled={!canSave}>
                  {saving ? t("club-settings-saving") : t("club-settings-save")}
                </button>
                {saved && (
                  <p className="hint ok" role="status">
                    {t("club-settings-saved")}
                  </p>
                )}
              </div>
            </form>

            <span className="label">{t("club-settings-invite")}</span>
            <div className="card pad">
              {settings.invite_link ? (
                <>
                  <div className="copy-row">
                    <input
                      className="field"
                      readOnly
                      aria-label={t("club-settings-invite-link")}
                      value={settings.invite_link}
                      onFocus={(event) => event.currentTarget.select()}
                    />
                    <button type="button" className="btn" onClick={() => void copyInvite()}>
                      {copied === "copied"
                        ? t("club-settings-invite-copied")
                        : t("club-settings-invite-copy")}
                    </button>
                  </div>
                  <p className="hint">{t("club-settings-invite-hint")}</p>
                  {copied === "failed" && (
                    <p className="hint problem" role="alert">
                      {t("club-settings-invite-copy-failed")}
                    </p>
                  )}
                </>
              ) : settings.invite_code ? (
                <p>{t("club-settings-invite-code-only", { code: settings.invite_code })}</p>
              ) : null}
            </div>

            <span className="label">{t("club-settings-group")}</span>
            <div className="card pad">
              {settings.tg_chat_id !== null ? (
                <>
                  <p>
                    {settings.linked_chat_title
                      ? t("club-settings-group-linked", { title: settings.linked_chat_title })
                      : t("club-settings-group-linked-missing-title")}
                  </p>
                  {!settings.linked_chat_title && (
                    <p className="hint problem">{t("club-settings-group-removed")}</p>
                  )}
                  <button
                    type="button"
                    className="btn soft"
                    onClick={() => void unlink()}
                    disabled={unlinking}
                  >
                    {unlinking
                      ? t("club-settings-group-unlinking")
                      : t("club-settings-group-unlink")}
                  </button>
                </>
              ) : (
                <>
                  <p>{t("club-settings-group-unlinked")}</p>
                  <button type="button" className="btn" onClick={() => setLinkingGroup(true)}>
                    {t("club-settings-group-link")}
                  </button>
                </>
              )}
              {linkError && (
                <p className="hint problem" role="alert">
                  {linkError}
                </p>
              )}
            </div>
          </>
        )}
      </div>
    </main>
  );
}
