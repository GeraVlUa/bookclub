import { useState } from "react";
import { AdminBlock } from "../admin/AdminBlock";
import { NewReading } from "../admin/NewReading";
import { useT } from "../i18n";
import { PERMISSIONS, useSession } from "../session";
import { initial } from "../ui/initial";
import { personName } from "../ui/name";
import { UserSettings } from "./UserSettings";

type Screen = "new-reading" | "user-settings" | null;

/** The "••• More" tab: profile, personal settings, and the admin block. */
export function More() {
  const t = useT();
  const session = useSession();
  const [screen, setScreen] = useState<Screen>(null);

  if (session.status !== "ready") return null;
  const { user, can } = session;
  const canManageReadings = can(PERMISSIONS.readingsManage);

  // Each form is a screen of its own (its own <main>), so it replaces this tab rather than
  // nesting. Rights are checked here as well as inside the screens; the server checks every call.
  if (screen === "new-reading" && canManageReadings)
    return <NewReading onBack={() => setScreen(null)} />;
  if (screen === "user-settings") return <UserSettings onBack={() => setScreen(null)} />;

  const name = personName(user.first_name, user.last_name) || user.first_name;

  return (
    <main className="more">
      <header className="nav">
        <h1>{t("more-title")}</h1>
      </header>
      <div className="body">
        <div className="card profile">
          {user.photo_url ? (
            <img className="av" src={user.photo_url} alt="" />
          ) : (
            <span className="av" aria-hidden="true">
              {initial(name)}
            </span>
          )}
          <b className="profile-name">{name}</b>
        </div>
        <span className="label">{t("more-settings-label")}</span>
        <div className="card">
          <button type="button" className="lrow" onClick={() => setScreen("user-settings")}>
            <span className="ic" aria-hidden="true">
              ⚙️
            </span>
            <span className="lrow-text">
              <b>{t("more-user-settings")}</b>
              <small>{t("more-user-settings-hint")}</small>
            </span>
            <span className="ch" aria-hidden="true">
              ›
            </span>
          </button>
        </div>
        <AdminBlock onNewReading={() => setScreen("new-reading")} />
      </div>
    </main>
  );
}
