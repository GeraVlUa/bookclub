import { useT } from "../i18n";

/** The Thoughts tab starts as a heading; notes arrive in a later stage. */
export function Notes() {
  const t = useT();
  return (
    <main className="notes">
      <header className="nav">
        <h1>{t("tab-notes")}</h1>
      </header>
    </main>
  );
}
