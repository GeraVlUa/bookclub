import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { L10nProvider } from "./i18n";
import { SessionProvider, useSession } from "./session";
import { More } from "./tabs/More";
import { initTelegram } from "./telegram";
import { SessionGate } from "./ui/Gate";
import "./ui/theme.css";

// Stage 1 has one screen. The tab bar and the other tabs arrive in stage 2.
function App() {
  // The locale is the member's own or the club's, once the server has said; until then the phone's.
  const { locale } = useSession();
  return (
    <L10nProvider locale={locale}>
      <SessionGate>
        <More />
      </SessionGate>
    </L10nProvider>
  );
}

initTelegram();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <SessionProvider>
      <App />
    </SessionProvider>
  </StrictMode>,
);
