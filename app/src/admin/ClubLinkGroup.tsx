import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/types";
import { useT } from "../i18n";

type LinkableChat = components["schemas"]["LinkableChat"];
type ClubSettings = components["schemas"]["ClubSettingsOut"];

/** The server refused a link change; pick the sentence from the status alone. */
export function linkErrorMessageId(status: number | undefined): string {
  if (status === 403) return "club-settings-group-link-forbidden";
  if (status === 404) return "club-settings-group-link-missing";
  if (status === 409) return "club-settings-group-link-taken";
  return "club-settings-group-link-failed";
}

/**
 * The groups the bot is in and the caller administers. Telegram cannot enumerate a person's
 * chats from a mini app, so this list is the bot's own installations filtered by Telegram's
 * admin answer for the caller; a group already linked to another club is left out server-side.
 */
export function ClubLinkGroup({
  onBack,
  onLinked,
}: {
  onBack: () => void;
  onLinked: (settings: ClubSettings) => void;
}) {
  const t = useT();
  const [chats, setChats] = useState<LinkableChat[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const [linkingId, setLinkingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    void (async () => {
      try {
        const { data } = await api.get("/api/clubs/linkable-chats");
        if (cancelled) return;
        if (!data) {
          setFailed(true);
          return;
        }
        setChats(data);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reload]);

  async function link(chat: LinkableChat) {
    if (linkingId !== null) return;
    setLinkingId(chat.tg_chat_id);
    setError(null);
    try {
      const { data, response } = await api.patch("/api/clubs/current/link", {
        body: { tg_chat_id: chat.tg_chat_id },
      });
      if (!data) {
        setError(t(linkErrorMessageId(response.status)));
        return;
      }
      onLinked(data);
    } catch {
      setError(t("club-settings-group-link-failed"));
    } finally {
      setLinkingId(null);
    }
  }

  return (
    <main className="link-group">
      <header className="nav">
        <button type="button" className="back" onClick={onBack} aria-label={t("link-group-back")}>
          ‹
        </button>
        <h1>{t("link-group-title")}</h1>
      </header>
      <div className="body">
        {failed ? (
          <>
            <p className="hint problem" role="alert">
              {t("link-group-load-failed")}
            </p>
            <button type="button" className="btn" onClick={() => setReload((n) => n + 1)}>
              {t("session-retry")}
            </button>
          </>
        ) : chats === null ? (
          <p className="hint">{t("link-group-loading")}</p>
        ) : chats.length === 0 ? (
          <>
            <div className="card empty-card">
              <h2>{t("link-group-empty-title")}</h2>
              <p>{t("link-group-empty-body")}</p>
            </div>
            <button type="button" className="btn soft" onClick={() => setReload((n) => n + 1)}>
              {t("link-group-refresh")}
            </button>
          </>
        ) : (
          <>
            <p className="hint">{t("link-group-choose-hint")}</p>
            <p className="hint">{t("club-settings-group-telegram-hint")}</p>
            <div className="card">
              {chats.map((chat) => (
                <button
                  key={chat.tg_chat_id}
                  type="button"
                  className="lrow"
                  disabled={linkingId !== null}
                  onClick={() => void link(chat)}
                >
                  <span className="ic" aria-hidden="true">
                    👥
                  </span>
                  <span className="lrow-text">
                    <b>{chat.title}</b>
                    {linkingId === chat.tg_chat_id && <small>{t("link-group-linking")}</small>}
                  </span>
                  <span className="ch" aria-hidden="true">
                    ›
                  </span>
                </button>
              ))}
            </div>
            <button type="button" className="btn soft" onClick={() => setReload((n) => n + 1)}>
              {t("link-group-refresh")}
            </button>
          </>
        )}
        {error && (
          <p className="hint problem" role="alert">
            {error}
          </p>
        )}
      </div>
    </main>
  );
}
