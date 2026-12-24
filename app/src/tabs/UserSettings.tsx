import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { components } from "../api/types";
import { useT } from "../i18n";
import { useSession } from "../session";
import { insideTelegram } from "../telegram";
import { useTimezones } from "../ui/useTimezones";

type Account = components["schemas"]["AccountOut"];

function saveErrorMessageId(status: number | undefined): string {
  if (status === 422) return "user-settings-save-invalid";
  return "user-settings-save-generic";
}

/**
 * The caller's own preferences — first and last name, app language and time zone — plus the
 * account state: whether an email is attached and confirmed, whether Telegram is connected, and
 * (in a browser only) the way out. Preferences are global across clubs; the club's own language
 * and zone stay in its admin settings.
 */
export function UserSettings({ onBack }: { onBack: () => void }) {
  const t = useT();
  const session = useSession();
  const zones = useTimezones();
  const ready = session.status === "ready";
  const user = ready ? session.user : null;

  const [firstName, setFirstName] = useState(user?.first_name ?? "");
  const [lastName, setLastName] = useState(user?.last_name ?? "");
  const [locale, setLocale] = useState<"en" | "ua">(
    ready && session.locale === "ua" ? "ua" : "en",
  );
  const [timezone, setTimezone] = useState(ready ? session.timezone : "UTC");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [account, setAccount] = useState<Account | null>(null);
  const [accountFailed, setAccountFailed] = useState(false);
  const [accountReload, setAccountReload] = useState(0);

  const [email, setEmail] = useState("");
  const [emailPassword, setEmailPassword] = useState("");
  const [emailBusy, setEmailBusy] = useState(false);
  const [emailError, setEmailError] = useState<string | null>(null);
  const [emailSent, setEmailSent] = useState<string | null>(null);
  const [resent, setResent] = useState(false);

  const [tgLink, setTgLink] = useState<string | null>(null);
  const [tgBusy, setTgBusy] = useState(false);
  const [tgError, setTgError] = useState<string | null>(null);
  const [tgCopied, setTgCopied] = useState(false);
  const [tgCopyFailed, setTgCopyFailed] = useState(false);

  useEffect(() => {
    if (!ready) return;
    let cancelled = false;
    setAccountFailed(false);
    void (async () => {
      try {
        const { data } = await api.get("/api/auth/me");
        if (cancelled) return;
        setAccount(data ?? null);
        if (!data) setAccountFailed(true);
      } catch {
        if (!cancelled) setAccountFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [ready, accountReload]);

  if (!ready || !user) return null;

  const options = zones.includes(timezone) ? zones : [timezone, ...zones];

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving || session.status !== "ready") return;
    setSaving(true);
    setSaved(false);
    setSaveError(null);
    try {
      const { data, response } = await api.patch("/api/users/me/settings", {
        body: {
          first_name: firstName.trim(),
          last_name: lastName.trim() === "" ? null : lastName.trim(),
          locale,
          timezone,
        },
      });
      if (!data) {
        setSaveError(t(saveErrorMessageId(response.status)));
        return;
      }
      session.applySettings(data);
      setFirstName(data.first_name);
      setLastName(data.last_name ?? "");
      setSaved(true);
    } catch {
      setSaveError(t("user-settings-save-generic"));
    } finally {
      setSaving(false);
    }
  }

  async function addEmail(event: FormEvent) {
    event.preventDefault();
    if (emailBusy || email.trim() === "" || emailPassword === "") return;
    setEmailBusy(true);
    setEmailError(null);
    try {
      const { data, response } = await api.post("/api/users/me/email", {
        body: { email: email.trim(), password: emailPassword },
      });
      if (!data) {
        setEmailError(
          t(response.status === 409 ? "account-add-email-error-taken" : "account-add-email-error-generic"),
        );
        return;
      }
      setEmailSent(email.trim());
      setEmail("");
      setEmailPassword("");
      setAccountReload((n) => n + 1);
    } catch {
      setEmailError(t("account-add-email-error-generic"));
    } finally {
      setEmailBusy(false);
    }
  }

  async function resendVerification() {
    if (account?.email === null || account?.email === undefined) return;
    setEmailBusy(true);
    try {
      const { data } = await api.post("/api/auth/resend-verification", {
        body: { email: account.email },
      });
      if (data) setResent(true);
    } catch {
      // The generic explanation is the resend button's own business; the row simply stays.
    } finally {
      setEmailBusy(false);
    }
  }

  async function requestTelegramLink() {
    if (tgBusy) return;
    setTgBusy(true);
    setTgError(null);
    try {
      const { data } = await api.post("/api/users/me/telegram/link");
      if (!data) {
        setTgError(t("account-telegram-error"));
        return;
      }
      setTgLink(data.link);
    } catch {
      setTgError(t("account-telegram-error"));
    } finally {
      setTgBusy(false);
    }
  }

  async function copyTgLink() {
    if (!tgLink) return;
    setTgCopyFailed(false);
    try {
      await navigator.clipboard.writeText(tgLink);
      setTgCopied(true);
    } catch {
      setTgCopied(false);
      setTgCopyFailed(true);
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
            <span className="label">{t("user-settings-first-name")}</span>
            <input
              className="field"
              value={firstName}
              onChange={(event) => {
                setFirstName(event.target.value);
                setSaved(false);
              }}
              autoComplete="given-name"
            />
          </label>
          <label className="stack group-label">
            <span className="label">{t("user-settings-last-name")}</span>
            <input
              className="field"
              value={lastName}
              onChange={(event) => {
                setLastName(event.target.value);
                setSaved(false);
              }}
              autoComplete="family-name"
            />
          </label>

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

        <span className="label group-label">{t("account-section")}</span>
        <div className="card pad">
          {accountFailed ? (
            <>
              <p className="hint problem" role="alert">
                {t("account-load-failed")}
              </p>
              <button
                type="button"
                className="btn"
                onClick={() => setAccountReload((n) => n + 1)}
              >
                {t("session-retry")}
              </button>
            </>
          ) : account === null ? (
            <p className="hint">{t("session-loading")}</p>
          ) : (
            <>
              {emailSent !== null && (
                <p className="hint ok" role="status">
                  {t("account-add-email-sent", { email: emailSent })}
                </p>
              )}
              {account.email === null ? (
                <>
                  <p>{t("account-email-none")}</p>
                  <form onSubmit={addEmail}>
                      <p className="hint">{t("account-add-email-hint")}</p>
                      <label className="stack">
                        <span className="label">{t("auth-email")}</span>
                        <input
                          className="field"
                          type="email"
                          value={email}
                          onChange={(event) => setEmail(event.target.value)}
                          autoComplete="email"
                        />
                      </label>
                      <label className="stack group-label">
                        <span className="label">{t("auth-password")}</span>
                        <input
                          className="field"
                          type="password"
                          value={emailPassword}
                          onChange={(event) => setEmailPassword(event.target.value)}
                          autoComplete="new-password"
                        />
                      </label>
                      {emailError && (
                        <p className="hint problem" role="alert">
                          {emailError}
                        </p>
                      )}
                      <button
                        type="submit"
                        className="btn"
                        disabled={emailBusy || email.trim() === "" || emailPassword === ""}
                      >
                        {emailBusy ? t("account-add-email-submitting") : t("account-add-email-submit")}
                      </button>
                    </form>
                </>
              ) : (
                <>
                  <p>
                    {account.email}
                    {" — "}
                    {account.email_verified
                      ? t("account-email-verified")
                      : t("account-email-unverified")}
                  </p>
                  {!account.email_verified && (
                    <>
                      <button
                        type="button"
                        className="btn soft"
                        onClick={() => void resendVerification()}
                        disabled={emailBusy}
                      >
                        {t("auth-resend")}
                      </button>
                      {resent && (
                        <p className="hint ok" role="status">
                          {t("auth-resend-sent")}
                        </p>
                      )}
                    </>
                  )}
                </>
              )}

              <span className="label group-label">Telegram</span>
              {account.telegram_linked ? (
                <p>{t("account-telegram-linked")}</p>
              ) : tgLink !== null ? (
                <>
                  <p className="hint">{t("account-telegram-hint")}</p>
                  <div className="copy-row">
                    <input
                      className="field"
                      readOnly
                      aria-label={t("account-telegram-link")}
                      value={tgLink}
                      onFocus={(event) => event.currentTarget.select()}
                    />
                    <button type="button" className="btn" onClick={() => void copyTgLink()}>
                      {tgCopied ? t("account-telegram-copied") : t("account-telegram-copy")}
                    </button>
                  </div>
                  {tgCopyFailed && (
                    <p className="hint problem" role="alert">
                      {t("account-telegram-copy-failed")}
                    </p>
                  )}
                </>
              ) : (
                <>
                  <p>{t("account-telegram-none")}</p>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void requestTelegramLink()}
                    disabled={tgBusy}
                  >
                    {t("account-telegram-connect")}
                  </button>
                  {tgError && (
                    <p className="hint problem" role="alert">
                      {tgError}
                    </p>
                  )}
                </>
              )}
            </>
          )}
        </div>

        <span className="label">{t("user-settings-club")}</span>
        <div className="card pad">
          <p>{t("user-settings-change-club-hint")}</p>
          <button type="button" className="btn soft" onClick={() => session.openChooser()}>
            {t("user-settings-change-club")}
          </button>
        </div>

        {!insideTelegram() && (
          <div className="card pad group-label">
            <button type="button" className="btn soft" onClick={() => void session.logout()}>
              {t("account-logout")}
            </button>
          </div>
        )}
      </div>
    </main>
  );
}
