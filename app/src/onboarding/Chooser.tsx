import { useState } from "react";
import { useT } from "../i18n";
import type { SessionValue } from "../session";
import { ClubCreate } from "./ClubCreate";

type ChooserSession = Extract<SessionValue, { status: "chooser" }>;

/**
 * The first screen after Telegram confirms who she is: the clubs she belongs to (a `club_users`
 * row each) and, when she may create one, the way to start a new club. No Telegram call is
 * involved, so this renders even when Telegram is unreachable.
 */
export function Chooser({ session }: { session: ChooserSession }) {
  const t = useT();
  const [creating, setCreating] = useState(session.startCreating);

  if (creating) {
    return <ClubCreate createClub={session.createClub} onBack={() => setCreating(false)} />;
  }

  return (
    <main className="chooser">
      <header className="nav">
        <h1>{t("chooser-title")}</h1>
      </header>
      <div className="body">
        {session.joinError && (
          <p className="hint problem" role="alert">
            {t("chooser-join-error")}
          </p>
        )}
        {session.clubs.length > 0 ? (
          <div className="card">
            {session.clubs.map((club) => (
              <button
                key={club.id}
                type="button"
                className="lrow"
                onClick={() => void session.enterClub(club.id)}
              >
                <span className="ic" aria-hidden="true">
                  📚
                </span>
                <span className="lrow-text">
                  <b>{club.title}</b>
                </span>
                <span className="ch" aria-hidden="true">
                  ›
                </span>
              </button>
            ))}
          </div>
        ) : (
          <div className="card empty-card">
            <h2>{t("chooser-empty-title")}</h2>
            <p>{t(session.canCreate ? "chooser-empty-body-create" : "chooser-empty-body")}</p>
          </div>
        )}
        {session.canCreate && (
          <div className="card">
            <button type="button" className="lrow" onClick={() => setCreating(true)}>
              <span className="ic" aria-hidden="true">
                ✨
              </span>
              <span className="lrow-text">
                <b>{t("chooser-create")}</b>
                <small>{t("chooser-create-hint")}</small>
              </span>
              <span className="ch" aria-hidden="true">
                ›
              </span>
            </button>
          </div>
        )}
      </div>
    </main>
  );
}

/** Re-exported for the tests that render the chooser on its own. */
export type { ChooserSession };
