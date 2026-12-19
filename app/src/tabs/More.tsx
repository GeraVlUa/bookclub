import { AdminBlock } from "../admin/AdminBlock";
import { useT } from "../i18n";
import { useSession } from "../session";

/** The "••• More" tab. Only the profile card and the admin block exist so far. */
export function More() {
  const t = useT();
  const { member } = useSession();
  if (!member) return null;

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
              {Array.from(member.first_name)[0]}
            </span>
          )}
          <b className="profile-name">{member.first_name}</b>
        </div>
        <AdminBlock />
      </div>
    </main>
  );
}
