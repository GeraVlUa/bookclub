import { useT } from "../i18n";
import { PERMISSIONS, useSession } from "../session";

/**
 * The admin section of the More tab, shown only to whoever holds the readings permission, so
 * nobody is shown a door they cannot open; this is presentation only. Every admin endpoint
 * re-checks the person's rights on the server. Club settings moved to the Club tab.
 */
export function AdminBlock({ onNewReading }: { onNewReading?: () => void }) {
  const t = useT();
  const session = useSession();
  if (session.status !== "ready" || !session.can(PERMISSIONS.readingsManage)) return null;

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
      </div>
    </section>
  );
}
