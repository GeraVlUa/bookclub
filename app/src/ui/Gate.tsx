import type { ReactNode } from "react";
import { useT } from "../i18n";
import { useSession, type SessionError } from "../session";

const PREFIX: Record<SessionError, string> = {
  invalid: "session-invalid",
  left: "session-left",
  "no-club": "session-no-club",
  failed: "session-failed",
};

// Opening again cannot fix a bad signature or a person who is not in the group.
const RETRYABLE: Record<SessionError, boolean> = {
  invalid: false,
  left: false,
  "no-club": true,
  failed: true,
};

/** Shows the children once the session is open; until then, says plainly why not. */
export function SessionGate({ children }: { children: ReactNode }) {
  const t = useT();
  const session = useSession();

  if (session.status === "ready") return <>{children}</>;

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
      <h1>{t(`${PREFIX[error]}-title`)}</h1>
      <p>{t(`${PREFIX[error]}-body`)}</p>
      {RETRYABLE[error] && (
        <button type="button" className="btn" onClick={retry}>
          {t("session-retry")}
        </button>
      )}
    </main>
  );
}
