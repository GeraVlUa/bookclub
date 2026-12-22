import { useEffect, useState } from "react";
import { useT } from "../i18n";
import { useSession } from "../session";

/**
 * The club switcher, opened from the club name in the header: the clubs she belongs to and,
 * when she may create one, the way to a new club. Switching resets the app to the Reading tab.
 */
export function ClubSwitcher({ onClose }: { onClose: () => void }) {
  const t = useT();
  const session = useSession();
  const [busy, setBusy] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (session.status !== "ready") return null;

  async function pick(clubId: number) {
    if (session.status !== "ready" || busy !== null) return;
    if (clubId === session.club.id) {
      onClose();
      return;
    }
    setBusy(clubId);
    setFailed(false);
    const ok = await session.switchClub(clubId);
    setBusy(null);
    if (ok) onClose();
    else setFailed(true);
  }

  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div
        className="sheet club-switcher"
        role="dialog"
        aria-modal="true"
        aria-label={t("club-switcher-title")}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="sheet-head">
          <h2>{t("club-switcher-title")}</h2>
          <button
            type="button"
            className="sheet-close"
            onClick={onClose}
            aria-label={t("club-switcher-close")}
          >
            ✕
          </button>
        </div>
        <div className="card">
          {session.clubs.map((club) => (
            <button
              key={club.id}
              type="button"
              className="lrow"
              aria-current={club.id === session.club.id ? "true" : undefined}
              disabled={busy !== null}
              onClick={() => void pick(club.id)}
            >
              <span className="ic" aria-hidden="true">
                📚
              </span>
              <span className="lrow-text">
                <b>{club.title}</b>
              </span>
              {club.id === session.club.id && (
                <span className="ch" aria-hidden="true">
                  ✓
                </span>
              )}
            </button>
          ))}
        </div>
        {session.canCreate && (
          <div className="card">
            <button
              type="button"
              className="lrow"
              disabled={busy !== null}
              onClick={() => session.openChooser(true)}
            >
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
        {failed && (
          <p className="hint problem" role="alert">
            {t("club-switcher-error")}
          </p>
        )}
      </div>
    </div>
  );
}
