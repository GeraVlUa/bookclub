import { useT } from "../i18n";
import { useSession } from "../session";

/**
 * The admin section of the More tab. Hidden for everyone but admins so nobody is shown a door
 * they cannot open; this is presentation only. Every admin endpoint re-checks the person's
 * rights on the server: Telegram's admin answer for a linked club, the stored role for an
 * unlinked one.
 */
export function AdminBlock({
  onNewReading,
  onClubSettings,
}: {
  onNewReading?: () => void;
  onClubSettings?: () => void;
}) {
  const t = useT();
  const { isAdmin } = useSession();
  if (!isAdmin) return null;

  return (
    <section>
      <span className="label">
        {t("more-admin-label")} <span className="adminbadge">{t("more-admin-badge")}</span>
      </span>
      <div className="card">
        <button type="button" className="lrow" onClick={onNewReading}>
          <span className="ic" aria-hidden="true">
            📕
          </span>
          <span className="lrow-text">
            <b>{t("more-new-reading")}</b>
            <small>{t("more-new-reading-hint")}</small>
          </span>
          <span className="ch" aria-hidden="true">
            ›
          </span>
        </button>
        <button type="button" className="lrow" onClick={onClubSettings}>
          <span className="ic" aria-hidden="true">
            ⚙️
          </span>
          <span className="lrow-text">
            <b>{t("more-club-settings")}</b>
            <small>{t("more-club-settings-hint")}</small>
          </span>
          <span className="ch" aria-hidden="true">
            ›
          </span>
        </button>
      </div>
    </section>
  );
}
