import type { ReactNode } from "react";
import { useT } from "../i18n";
import { Chooser } from "../onboarding/Chooser";
import { useSession, type SessionError } from "../session";

// Literal ids, so the strings can be found by searching for them.
const MESSAGES: Record<SessionError, { title: string; body: string }> = {
  invalid: { title: "session-invalid-title", body: "session-invalid-body" },
  outside: { title: "session-outside-title", body: "session-outside-body" },
  failed: { title: "session-failed-title", body: "session-failed-body" },
};

// Opening again cannot fix a bad signature, or a page that Telegram did not open.
const RETRYABLE: Record<SessionError, boolean> = {
  invalid: false,
  outside: false,
  failed: true,
};

/**
 * Shows the children once the session is open; until then, says plainly why not, or lets her
 * pick (or create) the club to open.
 */
export function SessionGate({ children }: { children: ReactNode }) {
  const t = useT();
  const session = useSession();

  if (session.status === "ready") return <>{children}</>;

  if (session.status === "chooser") return <Chooser session={session} />;

  if (session.status === "loading") {
    return (
      <main className="notice" aria-busy="true">
        <p>{t("session-loading")}</p>
      </main>
    );
  }

  const { error, retry } = session;
  return (
    <main className="notice" role="alert">
      <h1>{t(MESSAGES[error].title)}</h1>
      <p>{t(MESSAGES[error].body)}</p>
      {RETRYABLE[error] && (
        <button type="button" className="btn" onClick={retry}>
          {t("session-retry")}
        </button>
      )}
    </main>
  );
}
