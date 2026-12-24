import {useEffect, useState} from "react";
import {api} from "../api/client";
import type {components} from "../api/types";
import {useT} from "../i18n";
import {PERMISSIONS, useSession, type SessionValue} from "../session";
import {initial} from "../ui/initial";
import {personName} from "../ui/name";

type Member = components["schemas"]["ClubMemberOut"];
type ReadySession = Extract<SessionValue, {status: "ready"}>;

function roleLabelId(role: Member["role"]): string {
  if (role === "owner") return "members-role-owner";
  if (role === "moderator") return "members-role-moderator";
  return "members-role-member";
}

/**
 * The owner's member management, inside the club settings: who is in the club, and the three
 * things an owner can do about it — change a role, remove someone, hand the club over. Only the
 * owner has the permission (the server refuses everyone else); the list itself comes from
 * `club_members`, never from Telegram.
 */
export function ClubMembers() {
  const t = useT();
  const session = useSession();
  const ready = session.status === "ready";
  const canManage = ready && session.can(PERMISSIONS.membersManage);
  const clubId = canManage ? session.club.id : null;
  const [members, setMembers] = useState<Member[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [confirming, setConfirming] = useState<
    {kind: "remove" | "transfer"; member: Member} | null
  >(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (clubId === null) return; // no club open, or no permission: nothing to load, nothing shown
    let cancelled = false;
    setFailed(false);
    void (async () => {
      try {
        const {data} = await api.get("/api/clubs/current/members");
        if (cancelled) return;
        if (!Array.isArray(data)) {
          setFailed(true);
          return;
        }
        setMembers(data);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [clubId, reload]);

  if (!ready || !canManage) return null;
  // Narrowed once, here: everything below runs for the open club only.
  const active: ReadySession = session;

  async function changeRole(member: Member, role: "moderator" | "member") {
    if (busyId !== null) return;
    setBusyId(member.user_id);
    setError(null);
    try {
      const {data} = await api.patch("/api/clubs/current/members/{user_id}", {
        params: {path: {user_id: member.user_id}},
        body: {role},
      });
      if (!data) {
        setError(t("members-error"));
        return;
      }
      setMembers((current) =>
        current ? current.map((m) => (m.user_id === data.user_id ? data : m)) : current,
      );
    } catch {
      setError(t("members-error"));
    } finally {
      setBusyId(null);
    }
  }

  async function remove(member: Member) {
    if (busyId !== null) return;
    setBusyId(member.user_id);
    setError(null);
    try {
      const {response} = await api.del("/api/clubs/current/members/{user_id}", {
        params: {path: {user_id: member.user_id}},
      });
      if (response.status !== 204) {
        setError(t("members-error"));
        return;
      }
      setMembers((current) =>
        current ? current.filter((m) => m.user_id !== member.user_id) : current,
      );
      setConfirming(null);
    } catch {
      setError(t("members-error"));
    } finally {
      setBusyId(null);
    }
  }

  async function transfer(member: Member) {
    if (busyId !== null) return;
    setBusyId(member.user_id);
    setError(null);
    try {
      const {data} = await api.post("/api/clubs/current/ownership", {
        body: {user_id: member.user_id},
      });
      if (!data) {
        setError(t("members-error"));
        return;
      }
      // The handover changes *my* rights: ask the server again, and show the new list.
      await active.refreshClubSession();
      setConfirming(null);
      setReload((n) => n + 1);
    } catch {
      setError(t("members-error"));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="club-members">
      <span className="label">{t("members-section")}</span>
      {failed ? (
        <div className="card pad">
          <p className="hint problem" role="alert">
            {t("members-load-failed")}
          </p>
          <button type="button" className="btn" onClick={() => setReload((n) => n + 1)}>
            {t("session-retry")}
          </button>
        </div>
      ) : members === null ? (
        <p className="hint">{t("members-loading")}</p>
      ) : members.length === 0 ? (
        <div className="card empty-card">
          <p>{t("members-empty")}</p>
        </div>
      ) : (
        <div className="card">
          {members.map((member) => {
            const name = personName(member.first_name, member.last_name);
            const isOwner = member.role === "owner";
            const isConfirming =
              confirming?.member.user_id === member.user_id ? confirming : null;
            return (
              <div className="member-row" key={member.user_id}>
                {member.photo_url ? (
                  <img className="av av-sm" src={member.photo_url} alt="" />
                ) : (
                  <span className="av av-sm" aria-hidden="true">
                    {initial(name || member.first_name)}
                  </span>
                )}
                <span className="member-row-text">
                  <b>{name || member.first_name}</b>
                  {member.username && <small>@{member.username}</small>}
                </span>
                <span className="role-badge">{t(roleLabelId(member.role))}</span>
                {!isOwner && (
                  <div className="member-actions">
                    {isConfirming ? (
                      <div className="member-confirm">
                        <p>
                          {isConfirming.kind === "remove"
                            ? t("members-remove-confirm", {name})
                            : t("members-transfer-confirm", {name})}
                        </p>
                        <button
                          type="button"
                          className="btn soft"
                          disabled={busyId !== null}
                          onClick={() => setConfirming(null)}
                        >
                          {t("members-cancel")}
                        </button>
                        <button
                          type="button"
                          className="btn"
                          disabled={busyId !== null}
                          onClick={() =>
                            isConfirming.kind === "remove"
                              ? void remove(member)
                              : void transfer(member)
                          }
                        >
                          {isConfirming.kind === "remove"
                            ? t("members-remove")
                            : t("members-transfer-confirm-action")}
                        </button>
                      </div>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="btn soft"
                          disabled={busyId !== null}
                          onClick={() =>
                            void changeRole(
                              member,
                              member.role === "moderator" ? "member" : "moderator",
                            )
                          }
                        >
                          {member.role === "moderator"
                            ? t("members-make-member")
                            : t("members-make-moderator")}
                        </button>
                        <button
                          type="button"
                          className="btn soft"
                          disabled={busyId !== null}
                          onClick={() => setConfirming({kind: "transfer", member})}
                        >
                          {t("members-transfer")}
                        </button>
                        <button
                          type="button"
                          className="btn soft"
                          disabled={busyId !== null}
                          onClick={() => setConfirming({kind: "remove", member})}
                        >
                          {t("members-remove")}
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      {error && (
        <p className="hint problem" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
