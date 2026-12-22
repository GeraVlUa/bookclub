import { useState } from "react";
import { AdminBlock } from "../admin/AdminBlock";
import { ClubSettings } from "../admin/ClubSettings";
import { NewReading } from "../admin/NewReading";
import { useT } from "../i18n";
import { useSession } from "../session";
import { initial } from "../ui/initial";

type Screen = "new-reading" | "club-settings" | null;

/** The "••• More" tab. Only the profile card and the admin block exist so far. */
export function More() {
  const t = useT();
  const { user, isAdmin } = useSession();
  const [screen, setScreen] = useState<Screen>(null);
  if (!user) return null;

  // Each form is a screen of its own (its own <main>), so it replaces this tab rather than
  // nesting. Admin only here as well as inside the screens; the server checks every call.
  if (screen === "new-reading" && isAdmin) return <NewReading onBack={() => setScreen(null)} />;
  if (screen === "club-settings" && isAdmin) {
    return <ClubSettings onBack={() => setScreen(null)} />;
  }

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
              {initial(user.first_name)}
            </span>
          )}
          <b className="profile-name">{user.first_name}</b>
        </div>
        <AdminBlock
          onNewReading={() => setScreen("new-reading")}
          onClubSettings={() => setScreen("club-settings")}
        />
      </div>
    </main>
  );
}
