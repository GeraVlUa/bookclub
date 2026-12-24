import { useState } from "react";
import { ClubSettings } from "../admin/ClubSettings";
import { useT } from "../i18n";
import { PERMISSIONS, useSession } from "../session";

/** The Club tab. Only the header and the settings entry exist so far; the rest of the
 * club's shared life (next discussion, readings, yearly ranking) comes later. The entry is
 * shown to whoever holds the settings permission — presentation only, the server decides. */
export function Club() {
  const t = useT();
  const session = useSession();
  const [screen, setScreen] = useState<"settings" | null>(null);
  const canReadSettings = session.status === "ready" && session.can(PERMISSIONS.settingsRead);

  if (screen === "settings" && canReadSettings) {
    return <ClubSettings onBack={() => setScreen(null)} />;
  }

  return (
    <main className="club-tab">
      <header className="nav">
        <h1>{t("tab-club")}</h1>
      </header>
      <div className="body">
        {canReadSettings ? (
          <div className="card">
            <button type="button" className="lrow" onClick={() => setScreen("settings")}>
              <span className="ic" aria-hidden="true">
                ⚙️
              </span>
              <span className="lrow-text">
                <b>{t("club-tab-settings")}</b>
                <small>{t("club-tab-settings-hint")}</small>
              </span>
              <span className="ch" aria-hidden="true">
                ›
              </span>
            </button>
          </div>
        ) : (
          <div className="card empty-card">
            <h2>{t("club-tab-empty-title")}</h2>
            <p>{t("club-tab-empty-body")}</p>
          </div>
        )}
      </div>
    </main>
  );
}
