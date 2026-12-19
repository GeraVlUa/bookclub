import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { L10nProvider, useT } from "./i18n";
import { initTelegram } from "./telegram";
import "./ui/theme.css";

// Placeholder shell: real screens arrive in stage 2. The locale will come from the server's
// members.locale ?? clubs.locale ?? 'en' once the API exists.
function Shell() {
  const t = useT();
  return <h1>{t("app-title")}</h1>;
}

initTelegram();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <L10nProvider locale="en">
      <Shell />
    </L10nProvider>
  </StrictMode>,
);
