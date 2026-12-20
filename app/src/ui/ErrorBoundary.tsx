import { Component, type ErrorInfo, type ReactNode } from "react";
import { phoneLocale, safeText } from "../i18n";

/**
 * Catches whatever a render throws, a missing translation key included: `useT` throws on one on
 * purpose, and without a boundary that unmounts the whole tree inside Telegram, with no way back.
 *
 * The fallback must not fail for the reason it exists. So it does not use `useT` or any provider
 * (the provider may be what broke): it reads its words through `safeText`, in the phone's
 * language, and every one has an English fallback written right here.
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("The app crashed while rendering:", error, info.componentStack);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    const locale = phoneLocale();
    return (
      <main className="notice" role="alert">
        <h1>{safeText(locale, "app-crashed-title", "Something went wrong")}</h1>
        <p>{safeText(locale, "app-crashed-body", "The app hit a problem. Reload it to carry on.")}</p>
        <button type="button" className="btn" onClick={() => window.location.reload()}>
          {safeText(locale, "app-crashed-reload", "Reload")}
        </button>
      </main>
    );
  }
}
