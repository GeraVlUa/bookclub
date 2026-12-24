// The Telegram WebApp script is loaded by a plain <script> tag in index.html, never bundled.

/** The club's paper colour. The app is always light, so the Telegram chrome is painted to match. */
const PAPER = "#FDF2F4";

interface TelegramWebApp {
  initData: string;
  /** Parsed by Telegram on the client; used only for `start_param` (e.g. `join_<code>`). */
  initDataUnsafe?: { start_param?: string };
  HapticFeedback?: { impactOccurred(style: "light" | "medium" | "heavy" | "rigid" | "soft"): void };
  expand(): void;
  setHeaderColor(color: string): void;
  setBackgroundColor(color: string): void;
  setBottomBarColor(color: string): void;
}

declare global {
  interface Window {
    Telegram?: { WebApp?: TelegramWebApp };
  }
}

function webApp(): TelegramWebApp {
  const app = window.Telegram?.WebApp;
  if (!app) {
    throw new Error("Telegram WebApp is not available: open this app from inside Telegram");
  }
  return app;
}

/** The `window.Telegram.WebApp` handle. Throws outside Telegram. */
export const tg = new Proxy({} as TelegramWebApp, {
  get: (_target, prop) => {
    const app = webApp();
    const value = app[prop as keyof TelegramWebApp];
    return typeof value === "function" ? value.bind(app) : value;
  },
});

/** Runs one cosmetic call. An older client throws for what it does not know; the app still works. */
function cosmetic(call: () => void): void {
  try {
    call();
  } catch {
    // e.g. setHeaderColor with a hex colour throws WebAppHeaderColorKeyInvalid below Bot API 6.9.
    // The app is fine, it just keeps Telegram's default colours.
  }
}

/**
 * Expand to full height and paint the chrome in club colours. `themeParams` is ignored on purpose.
 *
 * A missing SDK throws, and must: the script failed to load and nothing will work. But each
 * chrome call is cosmetic and is guarded on its own, so one an old client rejects neither stops
 * the others nor stops the app from opening.
 */
export function initTelegram(): void {
  const app = webApp();
  cosmetic(() => app.expand());
  cosmetic(() => app.setHeaderColor(PAPER));
  cosmetic(() => app.setBackgroundColor(PAPER));
  cosmetic(() => app.setBottomBarColor(PAPER));
}

/** The raw, signed initData string; the server validates it, the client never parses it. */
export function getInitData(): string {
  return webApp().initData;
}

/** The `startapp` payload (`join_<code>`, `reading_<id>`), or "" when the app was opened plainly. */
export function getStartParam(): string {
  return webApp().initDataUnsafe?.start_param ?? "";
}

/**
 * True only when Telegram actually opened this page: the SDK script loads in an ordinary browser
 * too, but there `initData` stays empty. This is the one question the session asks to pick its
 * entry flow — initData auto-login inside Telegram, email/password outside it.
 */
export function insideTelegram(): boolean {
  try {
    return webApp().initData !== "";
  } catch {
    return false;
  }
}

/** The signed initData, or null when Telegram did not open this page. Never throws. */
export function telegramInitData(): string | null {
  try {
    const initData = webApp().initData;
    return initData === "" ? null : initData;
  } catch {
    return null;
  }
}

/** The `startapp` payload, or "" outside Telegram. Never throws. */
export function telegramStartParam(): string {
  try {
    return webApp().initDataUnsafe?.start_param ?? "";
  } catch {
    return "";
  }
}

/**
 * A light tap, to confirm that something was saved. Never throws and never needs Telegram: an
 * older client has no haptic engine, and a plain browser has no WebApp object worth the name.
 */
export function haptic(): void {
  try {
    window.Telegram?.WebApp?.HapticFeedback?.impactOccurred("light");
  } catch {
    // Feedback is a courtesy; failing to give it must never fail the save.
  }
}
