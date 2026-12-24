import type { ReactNode } from "react";
import { AuthGate } from "../auth/Auth";
import { useT } from "../i18n";
import { Chooser } from "../onboarding/Chooser";
import { useSession, type SessionError } from "../session";

// Literal ids, so the strings can be found by searching for them.
const MESSAGES: Record<SessionError, { title: string; body: string }> = {
  invalid: { title: "session-invalid-title", body: "session-invalid-body" },
  failed: { title: "session-failed-title", body: "session-failed-body" },
  link: { title: "auth-link-failed-title", body: "auth-link-failed-body" },
};

// Opening again cannot fix a bad signature or a refused link; a failure may be a blip.
const RETRYABLE: Record<SessionError, boolean> = {
  invalid: false,
  failed: true,
  link: false,
};

/**
 * Shows the children once the session is open; until then, says plainly why not, lets her pick
 * (or create) the club to open, or — in an ordinary browser — offers the sign-in screens.
 */
export function SessionGate({ children }: { children: ReactNode }) {
  const t = useT();
  const session = useSession();

  if (session.status === "ready") return <>{children}</>;

  if (session.status === "chooser") return <Chooser session={session} />;

  if (session.status === "auth") return <AuthGate />;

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
