// The Telegram WebApp script is loaded by a plain <script> tag in index.html, never bundled.

/** The club's paper colour. The app is always light, so the Telegram chrome is painted to match. */
const PAPER = "#FDF2F4";

interface TelegramWebApp {
  initData: string;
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

/** Expand to full height and paint the chrome in club colours. `themeParams` is ignored on purpose. */
export function initTelegram(): void {
  const app = webApp();
  app.expand();
  app.setHeaderColor(PAPER);
  app.setBackgroundColor(PAPER);
  app.setBottomBarColor(PAPER);
}

/** The raw, signed initData string; the server validates it, the client never parses it. */
export function getInitData(): string {
  return webApp().initData;
}
