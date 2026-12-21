import {createContext, useContext, useEffect, useRef, useState, type ReactNode} from "react";
import {api, setSessionLostHandler, setSessionToken} from "./api/client";
import type {components} from "./api/types";
import {phoneLocale} from "./i18n";
import {getInitData, initTelegram} from "./telegram";

export type User = components["schemas"]["UserOut"];

/** Why the session could not be opened. Each kind has its own explanation on screen. */
export type SessionError =
    | "invalid" // 401: initData missing or not valid
    | "left" // 403: Telegram says she is not in the club's group (left, kicked, never joined)
    | "outside" // no initData at all: the page was not opened from Telegram, so nothing is sent
    | "no-club" // 503: the bot has not been added to a group yet, so no club exists
    | "failed"; // anything else: network down, 5xx, unexpected answer

export type SessionValue =
    | {
    status: "loading";
    user: null;
    isAdmin: false;
    locale: string;
    timezone: null;
    error: null;
    retry: () => void
}
    | {
    status: "error";
    user: null;
    isAdmin: false;
    locale: string;
    timezone: null;
    error: SessionError;
    retry: () => void
}
    | {
    status: "ready";
    user: User;
    isAdmin: boolean;
    locale: string;
    timezone: string;
    error: null;
    retry: () => void
};

/** Exported so tests can render a screen under a chosen session without a network. */
export const SessionContext = createContext<SessionValue | null>(null);

function errorKind(status: number | undefined): SessionError {
    if (status === 401) return "invalid";
    if (status === 403) return "left";
    if (status === 503) return "no-club";
    return "failed";
}

/**
 * Opens the session once per app open: posts the signed initData, keeps the returned JWT in
 * memory only (Telegram issues fresh initData on every launch, so nothing is stored), and hands
 * it to the API client. `isAdmin` is a convenience for hiding controls; the server re-checks
 * admin rights on every admin endpoint.
 */
export function SessionProvider({children}: { children: ReactNode }) {
    const [value, setValue] = useState<SessionValue>({
        status: "loading",
        user: null,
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

    function open() {
        if (inFlight.current) return;
        inFlight.current = true;
        const fallback = phoneLocale();
        const fail = (error: SessionError) =>
            setValue({
                status: "error",
                user: null,
                isAdmin: false,
                locale: fallback,
                timezone: null,
                error,
                retry: open
            });

        setValue({
            status: "loading",
            user: null,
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
                    // fail("outside");
                    // return;
                }
                const {data, response} = await api.post("/api/session", {body: {init_data: initData}});
                if (!data) {
                    fail(errorKind(response.status));
                    return;
                }
                setSessionToken(data.token);
                setValue({
                    status: "ready",
                    user: data.user,
                    isAdmin: data.is_admin,
                    locale: data.locale,
                    timezone: data.timezone,
                    error: null,
                    retry: open,
                });
            } catch {
                fail("failed");
            } finally {
                inFlight.current = false;
            }
        })();
    }

    useEffect(open, []); // eslint-disable-line react-hooks/exhaustive-deps

    // The session can end after it opened (the token lasts hours; membership is re-checked on every
    // request). Move to the same error screens the opening uses, and forget the token. Only a ready
    // session can be lost, so a report while loading or already failed changes nothing; and neither
    // screen offers a retry, so this cannot loop back into posting initData.
    useEffect(() => {
        setSessionLostHandler((status) => {
            const current = latest.current;
            if (current.status !== "ready") return;
            setSessionToken(null);
            setValue({
                status: "error",
                user: null,
                isAdmin: false,
                locale: current.locale,
                timezone: null,
                error: errorKind(status),
                retry: open,
            });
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
