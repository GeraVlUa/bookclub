import { useState } from "react";
import { AdminBlock } from "../admin/AdminBlock";
import { NewReading } from "../admin/NewReading";
import { useT } from "../i18n";
import { useSession } from "../session";

const segmenter = new Intl.Segmenter(undefined, { granularity: "grapheme" });

/** The first user-perceived character, so an emoji or a combined mark is never cut in half. */
function initial(name: string): string {
  return segmenter.segment(name)[Symbol.iterator]().next().value?.segment ?? "";
}

/** The "••• More" tab. Only the profile card and the admin block exist so far. */
export function More() {
  const t = useT();
  const { member, isAdmin } = useSession();
  const [creating, setCreating] = useState(false);
  if (!member) return null;

  // The form is a screen of its own (its own <main>), so it replaces this tab rather than nesting.
  // Admin only here as well as inside the form; the server checks every call regardless.
  if (creating && isAdmin) return <NewReading onBack={() => setCreating(false)} />;

  return (
    <main className="more">
      <header className="nav">
        <h1>{t("more-title")}</h1>
      </header>
      <div className="body">
        <div className="card profile">
          {member.photo_url ? (
            <img className="av" src={member.photo_url} alt="" />
          ) : (
            <span className="av" aria-hidden="true">
              {initial(member.first_name)}
            </span>
          )}
          <b className="profile-name">{member.first_name}</b>
        </div>
        <AdminBlock onNewReading={() => setCreating(true)} />
      </div>
    </main>
  );
}
