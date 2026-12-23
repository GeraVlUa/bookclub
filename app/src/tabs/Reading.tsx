import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/types";
import { useT } from "../i18n";
import { useSession } from "../session";
import { haptic } from "../telegram";
import { Cover } from "../ui/Cover";
import { initial } from "../ui/initial";
import { ProgressBar } from "../ui/ProgressBar";
import { FAILURE_TEXT, ProgressSheet, type SaveFailure, type Unit } from "../ui/ProgressSheet";

type HomeReading = components["schemas"]["HomeReading"];
type Progress = components["schemas"]["ProgressOut"];

/** Rows shown before "N more"; her own row is always shown on top of these. */
const ROWS_SHOWN = 5;
const AVATAR_COLOURS = ["#F7B9CE", "#FBD9E3", "#F2C6D6", "#F7C9D8"];

const pctOf = (progress: Progress | null | undefined) => (progress ? Number(progress.pct) : 0);
const isFinished = (progress: Progress | null | undefined) => pctOf(progress) >= 100;
/** Whole percent, rounded; capped at 99 below the end, so 99.6 never reads as finished while the book is open. */
const wholePct = (pct: number) => (pct >= 100 ? 100 : Math.min(99, Math.round(pct)));

function failureOf(status: number | undefined): SaveFailure {
  if (status === 409) return "closed";
  if (status === 404) return "missing";
  return "generic";
}

type Loaded = { status: "loading" } | { status: "error" } | { status: "ready"; readings: HomeReading[]; stale: boolean };

export function Reading() {
  const t = useT();
  const [home, setHome] = useState<Loaded>({ status: "loading" });
  const [logging, setLogging] = useState<HomeReading | null>(null);
  const [joining, setJoining] = useState<number | null>(null);
  const [joinFailed, setJoinFailed] = useState<SaveFailure | null>(null);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/api/home");
      // A failed refresh keeps what she was looking at: the list is only stale, not gone.
      setHome((prev) =>
        data
          ? { status: "ready", readings: data.readings, stale: false }
          : prev.status === "ready"
            ? { ...prev, stale: true }
            : { status: "error" },
      );
    } catch {
      setHome((prev) => (prev.status === "ready" ? { ...prev, stale: true } : { status: "error" }));
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  async function join(readingId: number) {
    setJoining(readingId);
    setJoinFailed(null);
    try {
      const { error, response } = await api.post("/api/readings/{reading_id}/join", {
        params: { path: { reading_id: readingId } },
      });
      if (error !== undefined) setJoinFailed(failureOf(response.status));
      await load(); // 200 means already in; either way the server's list is the truth
    } catch {
      setJoinFailed("generic");
    } finally {
      setJoining(null);
    }
  }

  async function save(target: HomeReading, value: number, unit: Unit): Promise<SaveFailure | null> {
    const { error, response } = await api.post("/api/readings/{reading_id}/progress", {
      params: { path: { reading_id: target.reading.id } },
      body: { value, unit },
    });
    if (error !== undefined) {
      const failure = failureOf(response.status);
      if (failure !== "generic") void load(); // the list is stale: she should see the real state
      return failure;
    }
    haptic();
    void load(); // her move shifts the pace and her place among the others
    return null;
  }

  if (home.status === "loading") {
    return (
      <main className="reading notice" aria-busy="true">
        <p>{t("reading-loading")}</p>
      </main>
    );
  }
  if (home.status === "error") {
    return (
      <main className="reading notice">
        <p role="alert">{t("reading-load-failed")}</p>
        <button
          type="button"
          className="btn"
          onClick={() => {
            setHome({ status: "loading" });
            void load();
          }}
        >
          {t("session-retry")}
        </button>
      </main>
    );
  }

  // The ones she is in come first: they are what she opened the app for. Order is otherwise the server's.
  const readings = [...home.readings].sort((a, b) => Number(b.joined) - Number(a.joined));

  return (
    <main className="reading">
      <header className="nav">
        <h1>{t("reading-title")}</h1>
      </header>
      <div className="body">
        {readings.length === 0 && (
          <div className="card reading-empty">
            <b>{t("reading-empty-title")}</b>
            <p>{t("reading-empty-body")}</p>
          </div>
        )}
        {home.stale && (
          <p className="hint problem" role="status">
            {t("reading-stale")}
          </p>
        )}
        {joinFailed && (
          <p className="hint problem" role="alert">
            {t(FAILURE_TEXT[joinFailed])}
          </p>
        )}
        {readings.map((item, index) =>
          item.joined ? (
            <JoinedCard key={item.reading.id} item={item} first={index === 0} onLog={() => setLogging(item)} />
          ) : (
            <NotJoinedCard
              key={item.reading.id}
              item={item}
              joining={joining === item.reading.id}
              onJoin={() => void join(item.reading.id)}
            />
          ),
        )}
      </div>
      {logging && (
        <ProgressSheet
          // A fresh sheet per reading, so a typed number is never carried to another book.
          key={logging.reading.id}
          pages={logging.book.pages ?? null}
          currentPage={logging.my_progress?.page ?? null}
          currentPct={pctOf(logging.my_progress)}
          onSave={async (value, unit) => {
            const failure = await save(logging, value, unit);
            if (!failure) setLogging(null);
            return failure;
          }}
          onClose={() => setLogging(null)}
        />
      )}
    </main>
  );
}

/** A plain date, not an instant: built at local midnight so no time zone can move it a day. */
function formatDay(locale: string, iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Intl.DateTimeFormat(locale, { day: "numeric", month: "short" }).format(new Date(y, m - 1, d));
}

function Dates({ item }: { item: HomeReading }) {
  const t = useT();
  const { locale, timezone } = useSession();
  const { starts_on, ends_on, discussion_at } = item.reading;
  const plain = (iso: string) => formatDay(locale, iso);
  const when = discussion_at
    ? new Intl.DateTimeFormat(locale, {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
        timeZone: timezone ?? undefined,
      }).format(new Date(discussion_at))
    : null;
  return (
    <>
      {starts_on && ends_on && (
        <p className="reading-meta">{t("reading-window", { start: plain(starts_on), end: plain(ends_on) })}</p>
      )}
      {when && <p className="reading-meta">{t("reading-discussion", { when })}</p>}
    </>
  );
}

function JoinedCard({ item, first, onLog }: { item: HomeReading; first: boolean; onLog: () => void }) {
  const t = useT();
  const { locale } = useSession();
  const { book, reading } = item;
  const titleId = `reading-${reading.id}-title`;
  const pct = pctOf(item.my_progress);
  const pace = Number(item.pace_pct ?? 0);
  const hasPages = book.pages !== null && book.pages !== undefined;

  return (
    <article className="card reading-card" aria-labelledby={titleId}>
      <p className="reading-banner">
        {reading.status === "planned" && reading.starts_on
          ? t("reading-banner-planned", { start: formatDay(locale, reading.starts_on) })
          : t(first ? "reading-banner" : "reading-banner-parallel")}
      </p>
      <div className="reading-top">
        <Cover bookId={book.id} hasCover={book.has_cover} title={book.title} />
        <div className="reading-info">
          <h2 id={titleId}>{book.title}</h2>
          <p className="reading-author">{book.author}</p>
          {reading.group_label && <p className="reading-meta">{t("reading-group", { group: reading.group_label })}</p>}
          <div className="reading-pct" data-testid="my-pct">
            {isFinished(item.my_progress) ? "💋" : t("reading-percent", { pct: wholePct(pct) })}
          </div>
          <p className="reading-meta">
            {item.my_progress === null
              ? t("reading-not-started")
              : item.my_progress.page !== null && hasPages
                ? t("reading-page-of", { page: item.my_progress.page, pages: book.pages! })
                : ""}
          </p>
        </div>
      </div>
      <div className="reading-bar">
        <ProgressBar pct={pct} pacePct={pace} />
      </div>
      <div className="reading-legend">
        <span>{t("reading-you-short")}</span>
        <span className="handwritten">
          {pace > 0 ? t("reading-club-pace", { pct: wholePct(pace) }) : t("reading-club-not-started")}
        </span>
      </div>
      <button type="button" className="reading-cta" onClick={onLog}>
        {t(hasPages ? "reading-log-page" : "reading-log-percent")}
      </button>
      <Dates item={item} />
      <Readers item={item} />
    </article>
  );
}

function Readers({ item }: { item: HomeReading }) {
  const t = useT();
  const { user } = useSession()
  const [all, setAll] = useState(false);

  const rows = [
    { key: -1, name: t("reading-you"), progress: item.my_progress, mine: true, photo: null as string | null, id: user?.id ?? 0 },
    ...item.others.map((o) => ({ key: o.id, name: o.display_name || o.first_name, progress: o.progress, mine: false, photo: o.photo_url, id: o.id })),
  ].sort((a, b) => (b.progress ? pctOf(b.progress) : -1) - (a.progress ? pctOf(a.progress) : -1));
  const shown = all ? rows : rows.filter((r, i) => i < ROWS_SHOWN || r.mine);

  return (
    <section className="reading-readers">
      <div className="sect">
        <h3>{t("reading-readers-title")}</h3>
        <span>{t("reading-readers-count", { count: rows.length })}</span>
      </div>
      <ul className="reading-rows">
        {shown.map((r) => (
          <li key={r.key} className={r.mine ? "reading-row me" : "reading-row"}>
            {r.photo ? (
              <img className="av av-sm" src={r.photo} alt="" />
            ) : (
              <span
                className="av av-sm"
                aria-hidden="true"
                style={r.mine ? undefined : { background: AVATAR_COLOURS[r.id % AVATAR_COLOURS.length] }}
              >
                {r.mine ? t("reading-you-initial") : initial(r.name)}
              </span>
            )}
            <span className="reading-name">{r.name}</span>
            <ProgressBar pct={pctOf(r.progress)} pacePct={0} />
            <span className="reading-value">
              {isFinished(r.progress)
                ? "💋"
                : r.progress || r.mine
                  ? t("reading-percent", { pct: wholePct(pctOf(r.progress)) })
                  : t("reading-reader-no-progress")}
            </span>
          </li>
        ))}
      </ul>
      {!all && shown.length < rows.length && (
        <button type="button" className="reading-more" onClick={() => setAll(true)}>
          {t("reading-readers-more", { count: rows.length - shown.length })}
        </button>
      )}
    </section>
  );
}

/**
 * A reading she is not in: the book and a way in, nothing about who is reading or how far. The
 * pace and the people are shown only for a reading she has joined, so `pace_pct` is not read here
 * even if it arrives.
 */
function NotJoinedCard({ item, joining, onJoin }: { item: HomeReading; joining: boolean; onJoin: () => void }) {
  const t = useT();
  const { book, reading } = item;
  return (
    <article className="card reading-compact" aria-labelledby={`reading-${reading.id}-title`}>
      <div className="cover-sm">
        <Cover bookId={book.id} hasCover={book.has_cover} title={book.title} />
      </div>
      <div className="reading-info">
        <h3 id={`reading-${reading.id}-title`}>{book.title}</h3>
        <p className="reading-author">{book.author}</p>
        {reading.group_label && <span className="reading-meta">{t("reading-group", { group: reading.group_label })}</span>}
        <span className="reading-meta">{t("reading-not-joined")}</span>
      </div>
      <button type="button" className="reading-join" disabled={joining} onClick={onJoin}>
        {t(joining ? "reading-joining" : "reading-join")}
      </button>
    </article>
  );
}
