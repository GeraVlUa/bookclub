import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { L10nProvider, useT } from "./i18n";
import { SessionProvider, useSession } from "./session";
import { More } from "./tabs/More";
import { Reading } from "./tabs/Reading";
import { ErrorBoundary } from "./ui/ErrorBoundary";
import { SessionGate } from "./ui/Gate";
import "./ui/theme.css";

// Two tabs exist so far; the others arrive in stage 4, and then the bar grows.
function Tabs() {
  const t = useT();
  const [tab, setTab] = useState<"reading" | "more">("reading");
  const tabs = [
    { id: "reading", icon: "❤", label: t("tab-reading") },
    { id: "more", icon: "•••", label: t("tab-more") },
  ] as const;
  return (
    <>
      {tab === "reading" ? <Reading /> : <More />}
      <nav className="tabbar">
        {tabs.map(({ id, icon, label }) => (
          <button
            key={id}
            type="button"
            className="tabbar-tab"
            aria-current={tab === id ? "page" : undefined}
            onClick={() => setTab(id)}
          >
            <i aria-hidden="true">{icon}</i>
            {label}
          </button>
        ))}
      </nav>
    </>
  );
}

function App() {
  // The locale is the member's own or the club's, once the server has said; until then the phone's.
  const { locale } = useSession();
  return (
    <L10nProvider locale={locale}>
      <SessionGate>
        <Tabs />
      </SessionGate>
    </L10nProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ErrorBoundary>
      <SessionProvider>
        <App />
      </SessionProvider>
    </ErrorBoundary>
  </StrictMode>,
);
