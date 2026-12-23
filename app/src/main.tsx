import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { L10nProvider, useT } from "./i18n";
import { SessionProvider, useSession } from "./session";
import { Club } from "./tabs/Club";
import { More } from "./tabs/More";
import { Notes } from "./tabs/Notes";
import { Reading } from "./tabs/Reading";
import { Shelf } from "./tabs/Shelf";
import { ClubSwitcher } from "./ui/ClubSwitcher";
import { ErrorBoundary } from "./ui/ErrorBoundary";
import { SessionGate } from "./ui/Gate";
import "./ui/theme.css";

// The five mockup tabs, in the mockup's order. Thoughts is only a heading for now.
type Tab = "shelf" | "club" | "reading" | "notes" | "more";

export function Tabs() {
  const t = useT();
  const session = useSession();
  const [tab, setTab] = useState<Tab>("reading");
  const [switcher, setSwitcher] = useState(false);
  const clubId = session.status === "ready" ? session.club.id : null;

  // A different club is a different app context: start at the top of Reading again.
  useEffect(() => {
    setTab("reading");
    setSwitcher(false);
  }, [clubId]);

  if (session.status !== "ready") return null;

  const tabs: { id: Tab; icon: string; label: string }[] = [
    { id: "shelf", icon: "▦", label: t("tab-shelf") },
    { id: "club", icon: "☺", label: t("tab-club") },
    { id: "reading", icon: "❤", label: t("tab-reading") },
    { id: "notes", icon: "✎", label: t("tab-notes") },
    { id: "more", icon: "•••", label: t("tab-more") },
  ];

  return (
    <div className="app-shell">
      <header className="club-bar">
        <button
          type="button"
          className="club-switch"
          onClick={() => setSwitcher(true)}
          aria-label={t("club-switcher-open")}
        >
          <span className="club-switch-name">{session.club.title}</span>
          <span aria-hidden="true">▾</span>
        </button>
      </header>
      <div className="tab-content">
        {tab === "shelf" && <Shelf />}
        {tab === "club" && <Club />}
        {tab === "reading" && <Reading />}
        {tab === "notes" && <Notes />}
        {tab === "more" && <More />}
      </div>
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
      {switcher && <ClubSwitcher onClose={() => setSwitcher(false)} />}
    </div>
  );
}

function App() {
  // The app language is the member's own setting (or a fallback), once the server has said;
  // until then the phone's.
  const { locale } = useSession();
  return (
    <L10nProvider locale={locale}>
      <SessionGate>
        <Tabs />
      </SessionGate>
    </L10nProvider>
  );
}

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <ErrorBoundary>
        <SessionProvider>
          <App />
        </SessionProvider>
      </ErrorBoundary>
    </StrictMode>,
  );
}
