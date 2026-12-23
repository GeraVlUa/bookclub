import {createContext, useContext, useEffect, useRef, useState, type ReactNode} from "react";
import {api, setSessionLostHandler, setSessionToken} from "./api/client";
import type {components} from "./api/types";
import {phoneLocale} from "./i18n";
import {getInitData, getStartParam, initTelegram} from "./telegram";

export type User = components["schemas"]["UserOut"];
export type Club = components["schemas"]["ClubOut"];
export type SessionResponse = components["schemas"]["SessionResponse"];
export type ChooserResponse = components["schemas"]["ChooserResponse"];

/** Why the session could not be opened. Each kind has its own explanation on screen. */
export type SessionError =
    | "invalid" // 401: initData missing or not valid, or the session was lost
    | "outside" // no initData at all: the page was not opened from Telegram, so nothing is sent
    | "failed"; // anything else: network down, 5xx, unexpected answer

/** What creating a club answered: success means the session is already open on it. */
export type CreateClubResult = { ok: true } | { ok: false; status?: number };

export type SessionValue =
    | {
    status: "loading";
    user: null;
    club: null;
    isAdmin: false;
    locale: string;
    timezone: null;
    error: null;
    retry: () => void
}
    | {
    status: "error";
    user: null;
    club: null;
    isAdmin: false;
    locale: string;
    timezone: null;
    error: SessionError;
    retry: () => void
}
    | {
    status: "chooser";
    user: User;
    club: null;
    clubs: Club[];
    canCreate: boolean;
    /** An invite link opened the app, but its code was not recognised. */
    joinError: boolean;
    isAdmin: false;
    locale: string;
    timezone: null;
    error: null;
    retry: () => void;
    enterClub: (clubId: number) => Promise<boolean>;
    createClub: (input: { title: string; locale: "en" | "uk"; timezone: string }) => Promise<CreateClubResult>;
}
    | {
    status: "ready";
    user: User;
    club: Club;
    isAdmin: boolean;
    locale: string;
    timezone: string;
    error: null;
    retry: () => void;
};

/** Exported so tests can render a screen under a chosen session without a network. */
export const SessionContext = createContext<SessionValue | null>(null);

function readyValue(data: SessionResponse, retry: () => void): SessionValue {
    return {
        status: "ready",
        user: data.user,
        club: data.club,
        isAdmin: data.is_admin,
        locale: data.locale,
        timezone: data.timezone,
        error: null,
        retry,
    };
}

/**
 * Opens the app once per launch: posts the signed initData, shows the chooser of the clubs she
 * belongs to (joining first when the app was opened from a `join_<code>` invite link), and hands
 * the club-scoped JWT to the API client. The token lives in memory only — Telegram issues fresh
 * initData on every launch, so nothing is stored.
 */
export function SessionProvider({children}: { children: ReactNode }) {
    const [value, setValue] = useState<SessionValue>({
        status: "loading",
        user: null,
        club: null,
        isAdmin: false,
        locale: phoneLocale(),
        timezone: null,
        error: null,
        retry: () => {
        },
    });
    const latest = useRef(value); // what the lost-session handler below sees, without a stale closure
    latest.current = value;
    // StrictMode runs effects twice in development; a ref survives that, so initData is posted once.
    const inFlight = useRef(false);
    const initDataRef = useRef("");

    async function enterClub(clubId: number): Promise<boolean> {
        try {
            const {data} = await api.post("/api/session/club", {
                body: {init_data: initDataRef.current, club_id: clubId},
            });
            if (!data) {
                setValue(errorValue("failed", latest.current.locale, open));
                return false;
            }
            setSessionToken(data.token);
            setValue(readyValue(data, open));
            return true;
        } catch {
            setValue(errorValue("failed", latest.current.locale, open));
            return false;
        }
    }

    async function createClub(input: {
        title: string;
        locale: "en" | "uk";
        timezone: string;
    }): Promise<CreateClubResult> {
        try {
            const {data, response} = await api.post("/api/clubs", {
                body: {init_data: initDataRef.current, ...input},
            });
            if (!data) return {ok: false, status: response.status};
            setSessionToken(data.token);
            setValue(readyValue(data, open));
            return {ok: true};
        } catch {
            return {ok: false};
        }
    }

    function errorValue(error: SessionError, locale: string, retry: () => void): SessionValue {
        return {
            status: "error",
            user: null,
            club: null,
            isAdmin: false,
            locale,
            timezone: null,
            error,
            retry,
        };
    }

    function open() {
        if (inFlight.current) return;
        inFlight.current = true;
        const fallback = phoneLocale();
        const fail = (error: SessionError) => {
            setSessionToken(null);
            setValue(errorValue(error, fallback, open));
        };
        const showChooser = (data: ChooserResponse, joinError: boolean) => {
            setSessionToken(null);
            setValue({
                status: "chooser",
                user: data.user,
                club: null,
                clubs: data.clubs,
                canCreate: data.can_create,
                joinError,
                isAdmin: false,
                locale: fallback,
                timezone: null,
                error: null,
                retry: open,
                enterClub,
                createClub,
            });
        };

        setValue({
            status: "loading",
            user: null,
            club: null,
            isAdmin: false,
            locale: fallback,
            timezone: null,
            error: null,
            retry: open,
        });
        void (async () => {
            try {
                // Inside the try: if the Telegram script failed to load this throws, and the person
                // must see the generic failure screen rather than a blank page. A chrome call that an
                // older client rejects is swallowed inside initTelegram and never gets here.
                initTelegram();
                const initData = getInitData();
                if (!initData) {
                    // The SDK always loads, so it is present in an ordinary browser; empty initData is the
                    // signal that Telegram did not open this page. Do not post.
                    fail("outside");
                    return;
                }
                initDataRef.current = initData;
                const {data: chooser, response: chooserResponse} = await api.post("/api/session", {
                    body: {init_data: initData},
                });
                if (!chooser) {
                    fail(chooserResponse.status === 401 ? "invalid" : "failed");
                    return;
                }

                const startParam = getStartParam();
                if (startParam.startsWith("join_")) {
                    const code = startParam.slice("join_".length);
                    const {data: joined, response: joinResponse} = await api.post("/api/clubs/join", {
                        body: {init_data: initData, code},
                    });
                    if (!joined) {
                        if (joinResponse.status === 404) showChooser(chooser, true);
                        else fail("failed");
                        return;
                    }
                    const {data: session} = await api.post("/api/session/club", {
                        body: {init_data: initData, club_id: joined.club.id},
                    });
                    if (!session) {
                        fail("failed");
                        return;
                    }
                    setSessionToken(session.token);
                    setValue(readyValue(session, open));
                    return;
                }
                showChooser(chooser, false);
            } catch {
                fail("failed");
            } finally {
                inFlight.current = false;
            }
        })();
    }

    useEffect(open, []); // eslint-disable-line react-hooks/exhaustive-deps

    // The session can end after it opened (the token lasts hours; membership is re-checked on every
    // request). Move to the same error screen the opening uses, and forget the token. Only a ready
    // session can be lost, so a report while loading or already failed changes nothing; and the
    // screen offers no retry, so this cannot loop back into posting initData.
    useEffect(() => {
        setSessionLostHandler((_status) => {
            const current = latest.current;
            if (current.status !== "ready") return;
            setSessionToken(null);
            setValue(errorValue("invalid", current.locale, open));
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
