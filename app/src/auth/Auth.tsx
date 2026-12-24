import {useEffect, useRef, useState, type FormEvent, type ReactNode} from "react";
import {api} from "../api/client";
import {useT} from "../i18n";
import type {OpenedSession} from "../session";
import {useSession} from "../session";

/**
 * The screens an ordinary browser gets instead of Telegram: sign in, register, confirm an email,
 * forgot/reset a password. Inside Telegram none of this exists — initData opens the app directly.
 *
 * Email links land on this page with a one-time parameter (`?verify_email=`, `?reset_password=`,
 * `?link_email=`); those screens consume the parameter, clean the address bar, and never show a
 * raw key. Every failure is explained in the person's language; the server's status alone picks
 * the sentence.
 */

type Screen =
    | "login"
    | "register"
    | "verify"
    | "forgot"
    | "reset"
    | "verify-link"
    | "reset-token";

function urlParam(name: string): string | null {
    try {
        return new URLSearchParams(window.location.search).get(name);
    } catch {
        return null;
    }
}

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

/** The status of a refused auth call, mapped to the sentence shown under the form. */
function authErrorId(status: number | undefined): string {
    if (status === 422) return "auth-invalid";
    if (status === 429) return "auth-too-many";
    return "auth-error-generic";
}

function BackButton({onClick}: { onClick: () => void }) {
    const t = useT();
    return (
        <button type="button" className="back" onClick={onClick} aria-label={t("auth-back")}>
            ‹
        </button>
    );
}

function Shell({
    title,
    onBack,
    children,
}: {
    title: string;
    onBack?: () => void;
    children: ReactNode;
}) {
    return (
        <main className="auth">
            <header className="nav">
                {onBack ? <BackButton onClick={onBack} /> : null}
                <h1>{title}</h1>
            </header>
            <div className="body">{children}</div>
        </main>
    );
}

function LoginForm({
    signedIn,
    onRegister,
    onForgot,
    onVerify,
}: {
    signedIn: (data: OpenedSession) => void;
    onRegister: () => void;
    onForgot: () => void;
    onVerify: (email: string) => void;
}) {
    const t = useT();
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    // Shown when the account exists but the email is not confirmed: confirm it right here.
    const [needsVerification, setNeedsVerification] = useState(false);
    const [resent, setResent] = useState(false);

    const canSubmit = !busy && email.trim() !== "" && password !== "";

    async function submit(event: FormEvent) {
        event.preventDefault();
        if (!canSubmit) return;
        setBusy(true);
        setError(null);
        setNeedsVerification(false);
        setResent(false);
        try {
            const {data, response} = await api.post("/api/auth/login", {
                body: {email: email.trim(), password},
            });
            if (!data) {
                if (response.status === 401) setError(t("auth-login-error-bad"));
                else if (response.status === 403) setNeedsVerification(true);
                else setError(t(authErrorId(response.status)));
                return;
            }
            signedIn(data);
            return;
        } catch {
            setError(t("auth-error-generic"));
        } finally {
            setBusy(false);
        }
    }

    async function resend() {
        if (busy) return;
        setBusy(true);
        try {
            const {data} = await api.post("/api/auth/resend-verification", {
                body: {email: email.trim()},
            });
            if (data) setResent(true);
        } catch {
            setError(t("auth-error-generic"));
        } finally {
            setBusy(false);
        }
    }

    return (
        <Shell title={t("auth-login-title")}>
            <form onSubmit={submit}>
                <label className="stack">
                    <span className="label">{t("auth-email")}</span>
                    <input
                        className="field"
                        type="email"
                        value={email}
                        onChange={(event) => setEmail(event.target.value)}
                        autoComplete="email"
                    />
                </label>
                <label className="stack group-label">
                    <span className="label">{t("auth-password")}</span>
                    <input
                        className="field"
                        type="password"
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                        autoComplete="current-password"
                    />
                </label>
                {error && (
                    <p className="hint problem" role="alert">
                        {error}
                    </p>
                )}
                {needsVerification && (
                    <div className="card pad">
                        <p>{t("auth-login-error-verify")}</p>
                        <button type="button" className="btn soft" onClick={() => void resend()}>
                            {t("auth-resend")}
                        </button>
                        <button
                            type="button"
                            className="btn soft"
                            onClick={() => onVerify(email.trim())}
                        >
                            {t("auth-verify-open")}
                        </button>
                        {resent && (
                            <p className="hint ok" role="status">
                                {t("auth-resend-sent")}
                            </p>
                        )}
                    </div>
                )}
                <button type="submit" className="cta" disabled={!canSubmit}>
                    {busy ? t("auth-login-submitting") : t("auth-login-submit")}
                </button>
            </form>
            <div className="auth-links">
                <button type="button" className="auth-link" onClick={onRegister}>
                    {t("auth-to-register")}
                </button>
                <button type="button" className="auth-link" onClick={onForgot}>
                    {t("auth-to-forgot")}
                </button>
            </div>
        </Shell>
    );
}

function RegisterForm({
    onDone,
    onLogin,
}: {
    onDone: (email: string) => void;
    onLogin: () => void;
}) {
    const t = useT();
    const [firstName, setFirstName] = useState("");
    const [lastName, setLastName] = useState("");
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [done, setDone] = useState(false);

    const canSubmit =
        !busy &&
        firstName.trim() !== "" &&
        email.trim() !== "" &&
        password !== "";

    async function submit(event: FormEvent) {
        event.preventDefault();
        if (!canSubmit) return;
        setBusy(true);
        setError(null);
        try {
            const {data, response} = await api.post("/api/auth/register", {
                body: {
                    email: email.trim(),
                    password,
                    first_name: firstName.trim(),
                    last_name: lastName.trim() === "" ? null : lastName.trim(),
                },
            });
            if (!data) {
                if (response.status === 409) setError(t("auth-register-error-taken"));
                else if (response.status === 502 || response.status === 503)
                    setError(t("auth-register-error-mail"));
                else setError(t(authErrorId(response.status)));
                return;
            }
            setDone(true);
            return;
        } catch {
            setError(t("auth-error-generic"));
        } finally {
            setBusy(false);
        }
    }

    if (done) {
        return (
            <Shell title={t("auth-register-title")}>
                <div className="done">
                    <h2>{t("auth-register-done-title")}</h2>
                    <p>{t("auth-register-done-body", {email: email.trim()})}</p>
                    <button type="button" className="cta" onClick={() => onDone(email.trim())}>
                        {t("auth-verify-open")}
                    </button>
                    <button type="button" className="btn soft" onClick={onLogin}>
                        {t("auth-to-login")}
                    </button>
                </div>
            </Shell>
        );
    }

    return (
        <Shell title={t("auth-register-title")} onBack={onLogin}>
            <form onSubmit={submit}>
                <label className="stack">
                    <span className="label">{t("auth-register-first-name")}</span>
                    <input
                        className="field"
                        value={firstName}
                        onChange={(event) => setFirstName(event.target.value)}
                        autoComplete="given-name"
                    />
                </label>
                <label className="stack group-label">
                    <span className="label">{t("auth-register-last-name")}</span>
                    <input
                        className="field"
                        value={lastName}
                        onChange={(event) => setLastName(event.target.value)}
                        autoComplete="family-name"
                    />
                </label>
                <label className="stack group-label">
                    <span className="label">{t("auth-email")}</span>
                    <input
                        className="field"
                        type="email"
                        value={email}
                        onChange={(event) => setEmail(event.target.value)}
                        autoComplete="email"
                    />
                </label>
                <label className="stack group-label">
                    <span className="label">{t("auth-password")}</span>
                    <input
                        className="field"
                        type="password"
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                        autoComplete="new-password"
                    />
                </label>
                {error && (
                    <p className="hint problem" role="alert">
                        {error}
                    </p>
                )}
                <button type="submit" className="cta" disabled={!canSubmit}>
                    {busy ? t("auth-register-submitting") : t("auth-register-submit")}
                </button>
            </form>
            <div className="auth-links">
                <button type="button" className="auth-link" onClick={onLogin}>
                    {t("auth-to-login")}
                </button>
            </div>
        </Shell>
    );
}

function VerifyForm({email, onLogin}: { email: string; onLogin: () => void }) {
    const t = useT();
    const [code, setCode] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [done, setDone] = useState(false);
    const [resent, setResent] = useState(false);

    async function submit(event: FormEvent) {
        event.preventDefault();
        if (busy || code.trim() === "") return;
        setBusy(true);
        setError(null);
        try {
            const {data, response} = await api.post("/api/auth/verify-email", {
                body: {email, code: code.trim()},
            });
            if (!data) {
                setError(t(response.status === 400 ? "auth-verify-error" : authErrorId(response.status)));
                return;
            }
            setDone(true);
            return;
        } catch {
            setError(t("auth-error-generic"));
        } finally {
            setBusy(false);
        }
    }

    async function resend() {
        if (busy) return;
        setBusy(true);
        try {
            const {data} = await api.post("/api/auth/resend-verification", {body: {email}});
            if (data) setResent(true);
        } catch {
            setError(t("auth-error-generic"));
        } finally {
            setBusy(false);
        }
    }

    if (done) {
        return (
            <Shell title={t("auth-verify-title")}>
                <div className="done">
                    <h2>{t("auth-verify-done")}</h2>
                    <button type="button" className="cta" onClick={onLogin}>
                        {t("auth-to-login")}
                    </button>
                </div>
            </Shell>
        );
    }

    return (
        <Shell title={t("auth-verify-title")} onBack={onLogin}>
            <p className="hint">{t("auth-verify-hint")}</p>
            <form onSubmit={submit}>
                <label className="stack">
                    <span className="label">{t("auth-code")}</span>
                    <input
                        className="field"
                        inputMode="numeric"
                        value={code}
                        onChange={(event) => setCode(event.target.value)}
                        autoComplete="one-time-code"
                    />
                </label>
                {error && (
                    <p className="hint problem" role="alert">
                        {error}
                    </p>
                )}
                <button type="submit" className="cta" disabled={busy || code.trim() === ""}>
                    {busy ? t("auth-verify-submitting") : t("auth-verify-submit")}
                </button>
            </form>
            <div className="auth-links">
                <button type="button" className="auth-link" onClick={() => void resend()}>
                    {t("auth-resend")}
                </button>
                {resent && (
                    <p className="hint ok" role="status">
                        {t("auth-resend-sent")}
                    </p>
                )}
            </div>
        </Shell>
    );
}

/** The email link (`?verify_email=` / `?link_email=`) confirms the address by itself. */
function VerifyLinkScreen({token, onLogin}: {token: string; onLogin: () => void}) {
    const t = useT();
    const [state, setState] = useState<"pending" | "done" | "failed">("pending");
    const sent = useRef(false);

    useEffect(() => {
        if (sent.current) return;
        sent.current = true;
        clearUrlParam("verify_email");
        clearUrlParam("link_email");
        void (async () => {
            try {
                const {data} = await api.post("/api/auth/verify-email", {body: {token}});
                setState(data ? "done" : "failed");
            } catch {
                setState("failed");
            }
        })();
    }, [token]);

    if (state === "pending") {
        return (
            <Shell title={t("auth-verify-title")}>
                <p className="hint">{t("auth-verify-submitting")}</p>
            </Shell>
        );
    }
    return (
        <Shell title={t("auth-verify-title")}>
            <div className="done">
                <h2>{state === "done" ? t("auth-verify-done") : t("auth-link-bad")}</h2>
                <button type="button" className="cta" onClick={onLogin}>
                    {t("auth-to-login")}
                </button>
            </div>
        </Shell>
    );
}

function ForgotForm({onLogin, onReset}: {onLogin: () => void; onReset: () => void}) {
    const t = useT();
    const [email, setEmail] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [done, setDone] = useState(false);

    async function submit(event: FormEvent) {
        event.preventDefault();
        if (busy || email.trim() === "") return;
        setBusy(true);
        setError(null);
        try {
            const {data, response} = await api.post("/api/auth/forgot-password", {
                body: {email: email.trim()},
            });
            if (!data) {
                setError(t(authErrorId(response.status)));
                return;
            }
            setDone(true);
            return;
        } catch {
            setError(t("auth-error-generic"));
        } finally {
            setBusy(false);
        }
    }

    if (done) {
        return (
            <Shell title={t("auth-forgot-title")}>
                <div className="done">
                    <h2>{t("auth-forgot-done")}</h2>
                    <button type="button" className="cta" onClick={onLogin}>
                        {t("auth-to-login")}
                    </button>
                    <button type="button" className="btn soft" onClick={onReset}>
                        {t("auth-reset-open")}
                    </button>
                </div>
            </Shell>
        );
    }

    return (
        <Shell title={t("auth-forgot-title")} onBack={onLogin}>
            <p className="hint">{t("auth-forgot-hint")}</p>
            <form onSubmit={submit}>
                <label className="stack">
                    <span className="label">{t("auth-email")}</span>
                    <input
                        className="field"
                        type="email"
                        value={email}
                        onChange={(event) => setEmail(event.target.value)}
                        autoComplete="email"
                    />
                </label>
                {error && (
                    <p className="hint problem" role="alert">
                        {error}
                    </p>
                )}
                <button type="submit" className="cta" disabled={busy || email.trim() === ""}>
                    {busy ? t("auth-forgot-submitting") : t("auth-forgot-submit")}
                </button>
            </form>
        </Shell>
    );
}

/** The reset email link (`?reset_password=`): a new password, then sign in again. */
function ResetTokenScreen({token, onLogin}: {token: string; onLogin: () => void}) {
    const t = useT();
    const [password, setPassword] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [done, setDone] = useState(false);
    const sent = useRef(false);

    useEffect(() => {
        if (sent.current) return;
        sent.current = true;
        clearUrlParam("reset_password");
    }, []);

    async function submit(event: FormEvent) {
        event.preventDefault();
        if (busy || password === "") return;
        setBusy(true);
        setError(null);
        try {
            const {data, response} = await api.post("/api/auth/reset-password", {
                body: {token, new_password: password},
            });
            if (!data) {
                setError(t(response.status === 400 ? "auth-link-bad" : authErrorId(response.status)));
                return;
            }
            setDone(true);
            return;
        } catch {
            setError(t("auth-error-generic"));
        } finally {
            setBusy(false);
        }
    }

    if (done) {
        return (
            <Shell title={t("auth-reset-title")}>
                <div className="done">
                    <h2>{t("auth-reset-done")}</h2>
                    <button type="button" className="cta" onClick={onLogin}>
                        {t("auth-to-login")}
                    </button>
                </div>
            </Shell>
        );
    }

    return (
        <Shell title={t("auth-reset-title")} onBack={onLogin}>
            <form onSubmit={submit}>
                <label className="stack">
                    <span className="label">{t("auth-reset-password")}</span>
                    <input
                        className="field"
                        type="password"
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                        autoComplete="new-password"
                    />
                </label>
                {error && (
                    <p className="hint problem" role="alert">
                        {error}
                    </p>
                )}
                <button type="submit" className="cta" disabled={busy || password === ""}>
                    {busy ? t("auth-reset-submitting") : t("auth-reset-submit")}
                </button>
            </form>
        </Shell>
    );
}

function ResetForm({onLogin}: {onLogin: () => void}) {
    const t = useT();
    const [email, setEmail] = useState("");
    const [code, setCode] = useState("");
    const [password, setPassword] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [done, setDone] = useState(false);

    const canSubmit =
        !busy && email.trim() !== "" && code.trim() !== "" && password !== "";

    async function submit(event: FormEvent) {
        event.preventDefault();
        if (!canSubmit) return;
        setBusy(true);
        setError(null);
        try {
            const {data, response} = await api.post("/api/auth/reset-password", {
                body: {email: email.trim(), code: code.trim(), new_password: password},
            });
            if (!data) {
                setError(t(response.status === 400 ? "auth-verify-error" : authErrorId(response.status)));
                return;
            }
            setDone(true);
            return;
        } catch {
            setError(t("auth-error-generic"));
        } finally {
            setBusy(false);
        }
    }

    if (done) {
        return (
            <Shell title={t("auth-reset-title")}>
                <div className="done">
                    <h2>{t("auth-reset-done")}</h2>
                    <button type="button" className="cta" onClick={onLogin}>
                        {t("auth-to-login")}
                    </button>
                </div>
            </Shell>
        );
    }

    return (
        <Shell title={t("auth-reset-title")} onBack={onLogin}>
            <p className="hint">{t("auth-reset-hint")}</p>
            <form onSubmit={submit}>
                <label className="stack">
                    <span className="label">{t("auth-email")}</span>
                    <input
                        className="field"
                        type="email"
                        value={email}
                        onChange={(event) => setEmail(event.target.value)}
                        autoComplete="email"
                    />
                </label>
                <label className="stack group-label">
                    <span className="label">{t("auth-code")}</span>
                    <input
                        className="field"
                        inputMode="numeric"
                        value={code}
                        onChange={(event) => setCode(event.target.value)}
                        autoComplete="one-time-code"
                    />
                </label>
                <label className="stack group-label">
                    <span className="label">{t("auth-reset-password")}</span>
                    <input
                        className="field"
                        type="password"
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                        autoComplete="new-password"
                    />
                </label>
                {error && (
                    <p className="hint problem" role="alert">
                        {error}
                    </p>
                )}
                <button type="submit" className="cta" disabled={!canSubmit}>
                    {busy ? t("auth-reset-submitting") : t("auth-reset-submit")}
                </button>
            </form>
        </Shell>
    );
}

/**
 * The whole browser sign-in flow, entered from the gate when no Telegram session and no stored
 * token exist. An email link or invite code in the address bar decides the first screen; the rest
 * is navigation between the forms.
 */
export function AuthGate() {
    const session = useSession();
    const [screen, setScreen] = useState<Screen>(() => {
        if (urlParam("verify_email") || urlParam("link_email")) return "verify-link";
        if (urlParam("reset_password")) return "reset-token";
        return "login";
    });
    const [verifyEmail, setVerifyEmail] = useState("");

    if (session.status !== "auth") return null;
    const {signedIn} = session;

    const goLogin = () => setScreen("login");

    if (screen === "verify-link") {
        const token = urlParam("verify_email") ?? urlParam("link_email") ?? "";
        return <VerifyLinkScreen token={token} onLogin={goLogin} />;
    }
    if (screen === "reset-token") {
        const token = urlParam("reset_password") ?? "";
        return <ResetTokenScreen token={token} onLogin={goLogin} />;
    }
    if (screen === "register") {
        return (
            <RegisterForm
                onDone={(email) => {
                    setVerifyEmail(email);
                    setScreen("verify");
                }}
                onLogin={goLogin}
            />
        );
    }
    if (screen === "verify") {
        return <VerifyForm email={verifyEmail} onLogin={goLogin} />;
    }
    if (screen === "forgot")
        return <ForgotForm onLogin={goLogin} onReset={() => setScreen("reset")} />;
    if (screen === "reset") return <ResetForm onLogin={goLogin} />;
    return (
        <LoginForm
            signedIn={signedIn}
            onRegister={() => setScreen("register")}
            onForgot={() => setScreen("forgot")}
            onVerify={(email) => {
                setVerifyEmail(email);
                setScreen("verify");
            }}
        />
    );
}
