import {createContext, useContext, useEffect, useRef, useState, type ReactNode} from "react";
import {api, getStoredToken, setClubId, setSessionLostHandler, setSessionToken} from "./api/client";
import type {components} from "./api/types";
import {phoneLocale} from "./i18n";
import {initTelegram, insideTelegram, telegramInitData, telegramStartParam} from "./telegram";

export type User = components["schemas"]["UserOut"];
export type Club = components["schemas"]["ClubOut"];
export type SessionResponse = components["schemas"]["SessionResponse"];
export type OpenedSession = components["schemas"]["OpenedSessionOut"];
export type Role = components["schemas"]["SessionResponse"]["role"];
export type CreateClubInput = { title: string; locale: "en" | "ua"; timezone: string };
export type UserSettingsData = {
    locale: string;
    timezone: string;
    first_name: string;
    last_name: string | null;
};

/**
 * The club rights the UI asks about; they mirror `server/auth/permissions.py`. A session carries
 * the list, `can()` answers the question. Nothing in the interface derives rights from Telegram.
 */
export const PERMISSIONS = {
    settingsRead: "club.settings.read",
    settingsManage: "club.settings.manage",
    membersManage: "club.members.manage",
    groupLink: "club.group.link",
    booksManage: "club.books.manage",
    readingsManage: "club.readings.manage",
    readingsAnnounce: "club.readings.announce",
} as const;

/** Why the session could not be opened. Each kind has its own explanation on screen. */
export type SessionError =
    | "invalid" // 401: initData missing or not valid, or the session was lost
    | "failed" // anything else: network down, 5xx, unexpected answer
    | "link"; // the Telegram-link deep link was refused: invalid, expired or already used

/** What creating a club answered: success means the session is already open on it. */
export type CreateClubResult = { ok: true } | { ok: false; status?: number };

type Common = {
    locale: string;
    retry: () => void;
};

export type SessionValue =
    | (Common & {
          status: "loading";
          user: null;
          club: null;
          clubs: [];
          error: null;
      })
    | (Common & {
          status: "error";
          user: null;
          club: null;
          clubs: [];
          error: SessionError;
      })
    | (Common & {
          status: "auth";
          user: null;
          club: null;
          clubs: [];
          error: null;
          /** A browser sign-in succeeded: the chooser opens on the accounts clubs. */
          signedIn: (data: OpenedSession) => void;
      })
    | (Common & {
          status: "chooser";
          user: User;
          club: null;
          clubs: Club[];
          error: null;
          /** An invite link opened the app, but its code was not recognised. */
          joinError: boolean;
          /** Open the chooser straight on the create-club form (from the club switcher). */
          startCreating: boolean;
          enterClub: (clubId: number) => Promise<boolean>;
          createClub: (input: CreateClubInput) => Promise<CreateClubResult>;
          openChooser: (startCreating?: boolean) => void;
      })
    | (Common & {
          status: "ready";
          user: User;
          club: Club;
          clubs: Club[];
          error: null;
          role: Role;
          permissions: string[];
          can: (permission: string) => boolean;
          timezone: string;
          switchClub: (clubId: number) => Promise<boolean>;
          openChooser: (startCreating?: boolean) => void;
          createClub: (input: CreateClubInput) => Promise<CreateClubResult>;
          applySettings: (settings: UserSettingsData) => void;
          /** Re-ask the server for this club's role and permissions (after a transfer, say). */
          refreshClubSession: () => Promise<boolean>;
          /** Browser sign-out: revoke the refresh session and show the login screens. */
          logout: () => Promise<void>;
      });

/** Exported so tests can render a screen under a chosen session without a network. */
export const SessionContext = createContext<SessionValue | null>(null);

/** Removes one query parameter from the address bar, so a reload does not repeat the step. */
function clearUrlParam(name: string): void {
    try {
        const url = new URL(window.location.href);
        if (!url.searchParams.has(name)) return;
        url.searchParams.delete(name);
        window.history.replaceState(null, "", url.toString());
    } catch {
        // A URL we cannot parse: leaving the parameter is harmless.
    }
}

/** True when an email action in the address bar should win over any stored browser session. */
function hasAuthLink(): boolean {
    try {
        const params = new URLSearchParams(window.location.search);
        return (
            params.has("verify_email") ||
            params.has("link_email") ||
            params.has("reset_password")
        );
    } catch {
        return false;
    }
}

/**
 * Opens the app once per launch. Inside Telegram (a signed `initData` is present) it posts that
 * initData, handles `join_` and `link_` deep links, and shows the chooser. In an ordinary browser
 * it restores the stored access token through GET /api/session, or shows the sign-in screens; a
 * `?join=<code>` invite link is honoured once the person is signed in. An email link
 * (`?verify_email=`, `?link_email=`, `?reset_password=`) always opens the auth flow so it is not
 * lost behind a stored token. The token lives in browser storage and carries only the user — the
 * club rides along as `X-Club-Id`.
 */
export function SessionProvider({children}: { children: ReactNode }) {
    const [value, setValue] = useState<SessionValue>({
        status: "loading",
        user: null,
        club: null,
        clubs: [],
        error: null,
        locale: phoneLocale(),
        retry: () => {
        },
    });
    const latest = useRef(value); // what the lost-session handler below sees, without a stale closure
    latest.current = value;
    // StrictMode runs effects twice in development; a ref survives that, so the entry posts once.
    const inFlight = useRef(false);
    // A browser invite link (`?join=<code>`) waits here until the person is signed in.
    const pendingJoinRef = useRef<string | null>(null);
    if (pendingJoinRef.current === null) {
        const code = new URLSearchParams(window.location.search).get("join");
        if (code) pendingJoinRef.current = code;
    }

    function readyValue(data: SessionResponse, retry: () => void): SessionValue {
        setClubId(data.club.id);
        return {
            status: "ready",
            user: data.user,
            club: data.club,
            clubs: data.clubs,
            role: data.role,
            permissions: data.permissions,
            can: (permission: string) => data.permissions.includes(permission),
            locale: data.locale,
            timezone: data.timezone,
            error: null,
            retry,
            switchClub,
            openChooser,
            createClub,
            applySettings,
            refreshClubSession,
            logout,
        };
    }

    function chooserValue(
        user: User,
        clubs: Club[],
        locale: string,
        joinError: boolean,
        startCreating: boolean,
    ): SessionValue {
        setClubId(null);
        return {
            status: "chooser",
            user,
            club: null,
            clubs,
            error: null,
            joinError,
            startCreating,
            locale,
            retry: open,
            enterClub,
            createClub,
            openChooser,
        };
    }

    function authValue(locale: string): SessionValue {
        setClubId(null);
        return {
            status: "auth",
            user: null,
            club: null,
            clubs: [],
            error: null,
            locale,
            retry: open,
            signedIn,
        };
    }

    async function enterClub(clubId: number): Promise<boolean> {
        try {
            const {data} = await api.post("/api/session/club", {
                body: {club_id: clubId},
            });
            if (!data) {
                setValue(errorValue("failed", latest.current.locale, open));
                return false;
            }
            setValue(readyValue(data, open));
            return true;
        } catch {
            setValue(errorValue("failed", latest.current.locale, open));
            return false;
        }
    }

    async function switchClub(clubId: number): Promise<boolean> {
        try {
            const {data} = await api.post("/api/session/club", {
                body: {club_id: clubId},
            });
            if (!data) return false;
            setValue(readyValue(data, open));
            return true;
        } catch {
            return false;
        }
    }

    async function createClub(input: CreateClubInput): Promise<CreateClubResult> {
        try {
            const {data, response} = await api.post("/api/clubs", {body: input});
            if (!data) return {ok: false, status: response.status};
            setValue(readyValue(data, open));
            return {ok: true};
        } catch {
            return {ok: false};
        }
    }

    /** A browser sign-in succeeded: open the chooser, or join the pending invite code first. */
    function signedIn(data: OpenedSession) {
        setSessionToken(data.token);
        const code = pendingJoinRef.current;
        if (code === null) {
            setValue(chooserValue(data.user, data.clubs, latest.current.locale, false, false));
            return;
        }
        pendingJoinRef.current = null;
        void finishWith(code, data.user, data.clubs);
    }

    /**
     * Joins by invite code and opens the joined club. A code the server does not know is not a
     * failure of the app: the chooser opens with a clear message instead.
     */
    async function finishWith(code: string, user: User, clubs: Club[]) {
        try {
            const {data: joined, response} = await api.post("/api/clubs/join", {
                body: {code},
            });
            if (!joined) {
                clearUrlParam("join");
                if (response.status === 404) {
                    setValue(chooserValue(user, clubs, latest.current.locale, true, false));
                } else {
                    setValue(errorValue("failed", latest.current.locale, open));
                }
                return;
            }
            const {data: session} = await api.post("/api/session/club", {
                body: {club_id: joined.club.id},
            });
            if (!session) {
                setValue(errorValue("failed", latest.current.locale, open));
                return;
            }
            clearUrlParam("join");
            setValue(readyValue(session, open));
        } catch {
            setValue(errorValue("failed", latest.current.locale, open));
        }
    }

    function applySettings(settings: UserSettingsData) {
        setValue((current) => {
            if (current.status !== "ready") return current;
            return {
                ...current,
                locale: settings.locale,
                timezone: settings.timezone,
                user: {
                    ...current.user,
                    first_name: settings.first_name,
                    last_name: settings.last_name,
                },
            };
        });
    }

    /** Go back to the chooser with the clubs already known; no new request is made. */
    function openChooser(startCreating = false) {
        const current = latest.current;
        if (current.status === "ready") {
            setClubId(null);
            setValue(
                chooserValue(
                    current.user,
                    current.clubs,
                    current.locale,
                    false,
                    startCreating,
                ),
            );
        } else if (current.status === "chooser") {
            setValue({...current, startCreating});
        }
    }

    /** Re-ask for the open club's role and permissions, e.g. after handing the club over. */
    async function refreshClubSession(): Promise<boolean> {
        const current = latest.current;
        if (current.status !== "ready") return false;
        try {
            const {data} = await api.post("/api/session/club", {
                body: {club_id: current.club.id},
            });
            if (!data) return false;
            setValue(readyValue(data, current.retry));
            return true;
        } catch {
            return false;
        }
    }

    async function logout() {
        try {
            await api.post("/api/auth/logout");
        } catch {
            // The refresh cookie may already be gone; signing out of the browser is the point.
        }
        setSessionToken(null);
        setValue(authValue(latest.current.locale));
    }

    function errorValue(error: SessionError, locale: string, retry: () => void): SessionValue {
        setClubId(null); // no club is open behind an error screen either
        return {
            status: "error",
            user: null,
            club: null,
            clubs: [],
            error,
            locale,
            retry,
        };
    }

    function open() {
        if (inFlight.current) return;
        inFlight.current = true;
        const fallback = phoneLocale();
        const fail = (error: SessionError) => {
            // A refused identity is final for this launch; a network failure is worth retrying
            // with the token still in place.
            if (error !== "failed") setSessionToken(null);
            setValue(errorValue(error, fallback, open));
        };

        setClubId(null); // a re-open starts from no club, whatever the previous state held
        setValue({
            status: "loading",
            user: null,
            club: null,
            clubs: [],
            error: null,
            locale: fallback,
            retry: open,
        });
        void (async () => {
            try {
                // An email link in the address bar is a one-time account action: process it even
                // when this browser still has a stored session.
                if (hasAuthLink()) {
                    setValue(authValue(fallback));
                    return;
                }
                // Inside the try: if the Telegram script failed to load this throws, and a person
                // inside Telegram must see the generic failure screen rather than a blank page. A
                // chrome call that an older client rejects is swallowed inside initTelegram.
                const initData = telegramInitData();
                if (initData !== null) {
                    initTelegram();
                    const startParam = telegramStartParam();
                    if (startParam.startsWith("link_")) {
                        // The browser profile asked to connect this Telegram account.
                        const {data, response} = await api.post("/api/auth/link-telegram", {
                            body: {init_data: initData, token: startParam.slice("link_".length)},
                        });
                        if (!data) {
                            fail(response.status === 401 ? "invalid" : "link");
                            return;
                        }
                        setSessionToken(data.token);
                        setValue(chooserValue(data.user, data.clubs, fallback, false, false));
                        return;
                    }
                    const {data, response} = await api.post("/api/session", {
                        body: {init_data: initData},
                    });
                    if (!data) {
                        fail(response.status === 401 ? "invalid" : "failed");
                        return;
                    }
                    setSessionToken(data.token);
                    if (startParam.startsWith("join_")) {
                        await finishWith(startParam.slice("join_".length), data.user, data.clubs);
                        return;
                    }
                    setValue(chooserValue(data.user, data.clubs, fallback, false, false));
                    return;
                }

                // An ordinary browser: restore the stored session, or ask for credentials.
                if (getStoredToken() !== null) {
                    const {data, response} = await api.get("/api/session");
                    if (data) {
                        setSessionToken(data.token);
                        const code = pendingJoinRef.current;
                        if (code !== null) {
                            pendingJoinRef.current = null;
                            await finishWith(code, data.user, data.clubs);
                        } else {
                            setValue(chooserValue(data.user, data.clubs, fallback, false, false));
                        }
                        return;
                    }
                    if (response.status === 401) {
                        // The client already tried to refresh; this browser is simply signed out.
                        setSessionToken(null);
                        setValue(authValue(fallback));
                        return;
                    }
                    fail("failed");
                    return;
                }
                setValue(authValue(fallback));
            } catch {
                fail("failed");
            } finally {
                inFlight.current = false;
            }
        })();
    }

    useEffect(open, []); // eslint-disable-line react-hooks/exhaustive-deps

    // The session can end after it opened (membership is re-checked on every request). Inside
    // Telegram the only way back is opening the app again; in a browser the login screens are
    // right there, so the person is moved to them instead of a dead end. Only a ready session can
    // be lost, so a report while loading or already failed changes nothing.
    useEffect(() => {
        setSessionLostHandler(() => {
            const current = latest.current;
            if (current.status !== "ready") return;
            setSessionToken(null);
            setValue(
                insideTelegram()
                    ? errorValue("invalid", current.locale, open)
                    : authValue(current.locale),
            );
        });
        return () => setSessionLostHandler(null);
    }, []); // eslint-disable-line react-hooks/exhaustive-deps

    return <SessionContext value={value}>{children}</SessionContext>;
}

export function useSession(): SessionValue {
    const value = useContext(SessionContext);
    if (!value) throw new Error("useSession must be used inside a SessionProvider");
    return value;
}
