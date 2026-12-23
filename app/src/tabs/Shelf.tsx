import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { components } from "../api/types";
import { useT } from "../i18n";
import { useSession } from "../session";
import { Cover } from "../ui/Cover";
import { ShelfEditor } from "./ShelfEditor";

type ShelfItem = components["schemas"]["ShelfItem"];
type ShelfPage = components["schemas"]["ShelfPage"];
type ShelfStats = components["schemas"]["ShelfStatsOut"];
type ShelfStatus = ShelfItem["status"];
type View = "grid" | "list";
type EditorState = { mode: "add" } | { mode: "edit"; item: ShelfItem };

const STATUSES: ShelfStatus[] = ["read", "reading", "own"];
const STATUS_LABEL: Record<ShelfStatus, string> = {
  read: "shelf-status-read",
  reading: "shelf-status-reading",
  own: "shelf-status-own",
};
const EARLIEST_YEAR = 2000;

function parseDay(iso: string): Date | undefined {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!match) return undefined;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 12);
  return Number.isNaN(date.getTime()) ? undefined : date;
}

function formatDay(locale: string, iso: string): string {
  const day = parseDay(iso);
  if (!day) return iso;
  return new Intl.DateTimeFormat(locale, {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(day);
}

function monthName(locale: string, month: number): string {
  return new Intl.DateTimeFormat(locale, { month: "long" }).format(
    new Date(2000, month - 1, 1, 12),
  );
}

function formatNumber(locale: string, value: number): string {
  return new Intl.NumberFormat(locale).format(value);
}

export function Shelf() {
  const t = useT();
  const { locale } = useSession();
  const currentYear = new Date().getFullYear();

  const [year, setYear] = useState(currentYear);
  const [status, setStatus] = useState<ShelfStatus>("read");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [view, setView] = useState<View>("grid");
  const [page, setPage] = useState(1);

  const [list, setList] = useState<ShelfPage | null>(null);
  const [listError, setListError] = useState(false);
  const [listLoading, setListLoading] = useState(true);

  const [stats, setStats] = useState<ShelfStats | null>(null);
  const [statsError, setStatsError] = useState(false);
  const [statsLoading, setStatsLoading] = useState(true);

  const [reload, setReload] = useState(0);
  const [editor, setEditor] = useState<EditorState | null>(null);

  const years = Array.from(
    { length: Math.max(1, currentYear - EARLIEST_YEAR + 1) },
    (_, index) => currentYear - index,
  );
  if (!years.includes(year)) years.push(year);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQuery(search);
      setPage(1);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    let current = true;
    setListError(false);
    setListLoading(true);
    const from = `${year}-01-01`;
    const to = `${year}-12-31`;
    void (async () => {
      try {
        const { data } = await api.get("/api/books", {
          params: {
            query: {
              status,
              q: query.trim() || undefined,
              from,
              to,
              page,
            },
          },
        });
        if (!current) return;
        if (!data) {
          setListError(true);
          setListLoading(false);
          return;
        }
        setList(data);
        setListLoading(false);
      } catch {
        if (!current) return;
        setListError(true);
        setListLoading(false);
      }
    })();
    return () => {
      current = false;
    };
  }, [status, query, year, page, reload]);

  useEffect(() => {
    let current = true;
    setStatsError(false);
    setStatsLoading(true);
    const from = `${year}-01-01`;
    const to = `${year}-12-31`;
    void (async () => {
      try {
        const { data } = await api.get("/api/books/stats", {
          params: { query: { from, to } },
        });
        if (!current) return;
        if (!data) {
          setStatsError(true);
          setStatsLoading(false);
          return;
        }
        setStats(data);
        setStatsLoading(false);
      } catch {
        if (!current) return;
        setStatsError(true);
        setStatsLoading(false);
      }
    })();
    return () => {
      current = false;
    };
  }, [year, reload]);

  function openEdit(item: ShelfItem) {
    setEditor({ mode: "edit", item });
  }

  const counts = list?.counts ?? { read: 0, reading: 0, own: 0 };
  const pages = list ? Math.max(1, Math.ceil(list.total / list.page_size)) : 1;
  const maxMonthly = stats ? Math.max(0, ...stats.monthly) : 0;

  return (
    <main className="shelf">
      <header className="nav shelf-nav">
        <h1>{t("shelf-title")}</h1>
        <select
          className="shelf-year-select"
          aria-label={t("shelf-year-label")}
          value={year}
          onChange={(event) => {
            setYear(Number(event.target.value));
            setPage(1);
          }}
        >
          {years.map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
        </select>
      </header>

      <div className="body shelf-body">
        {statsError ? (
          <div className="card pad shelf-stats-error">
            <p role="alert">{t("shelf-stats-load-failed")}</p>
            <button type="button" className="btn" onClick={() => setReload((n) => n + 1)}>
              {t("shelf-retry")}
            </button>
          </div>
        ) : (
          <section className="nums" aria-label={t("shelf-year-title")} aria-busy={statsLoading}>
            <div className="num">
              <b>{stats ? formatNumber(locale, stats.books_read) : "…"}</b>
              <span>{t("shelf-stat-books", { count: stats?.books_read ?? 0 })}</span>
            </div>
            <div className="num">
              <b>{stats ? formatNumber(locale, stats.pages_read) : "…"}</b>
              <span>{t("shelf-stat-pages", { count: stats?.pages_read ?? 0 })}</span>
            </div>
            <div className="num">
              <b>{stats ? formatNumber(locale, stats.discussions) : "…"}</b>
              <span>{t("shelf-stat-discussions", { count: stats?.discussions ?? 0 })}</span>
            </div>
          </section>
        )}

        <div className="seg shelf-filter" role="radiogroup" aria-label={t("shelf-status-label")}>
          {STATUSES.map((value) => (
            <label key={value} className={status === value ? "on" : ""}>
              <input
                type="radio"
                name="shelf-filter"
                className="visually-hidden"
                checked={status === value}
                onChange={() => {
                  setStatus(value);
                  setPage(1);
                }}
              />
              {t(STATUS_LABEL[value])} {counts[value]}
            </label>
          ))}
        </div>

        <button
          type="button"
          className="cta shelf-add"
          onClick={() => setEditor({ mode: "add" })}
        >
          {t("shelf-add")}
        </button>

        <div className="shelf-tools">
          <label className="stack shelf-search">
            <span className="visually-hidden">{t("shelf-search-label")}</span>
            <input
              type="search"
              className="field"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={t("shelf-search-placeholder")}
            />
          </label>
          <div className="seg shelf-view" role="radiogroup" aria-label={t("shelf-view-label")}>
            {(["grid", "list"] as const).map((value) => (
              <label key={value} className={view === value ? "on" : ""}>
                <input
                  type="radio"
                  name="shelf-view"
                  className="visually-hidden"
                  checked={view === value}
                  onChange={() => setView(value)}
                />
                {t(value === "grid" ? "shelf-view-grid" : "shelf-view-list")}
              </label>
            ))}
          </div>
        </div>

        {listError ? (
          <div className="card empty-card shelf-error">
            <p role="alert">{t("shelf-load-failed")}</p>
            <button type="button" className="btn" onClick={() => setReload((n) => n + 1)}>
              {t("shelf-retry")}
            </button>
          </div>
        ) : list === null ? (
          <div className="card empty-card" aria-busy="true">
            <p>{t("shelf-loading")}</p>
          </div>
        ) : (
          <div aria-busy={listLoading}>
            {list.items.length === 0 ? (
              <div className="card empty-card shelf-empty">
                {query.trim() !== "" ? (
                  <p>{t("shelf-empty-filtered")}</p>
                ) : (
                  <>
                    <h2>{t("shelf-empty-title")}</h2>
                    <p>{t("shelf-empty-body")}</p>
                  </>
                )}
              </div>
            ) : view === "grid" ? (
              <div className="shelf-grid">
                {list.items.map((item) => (
                  <button
                    key={item.book.id}
                    type="button"
                    className="gitem"
                    aria-label={t("shelf-open-edit", { title: item.book.title })}
                    onClick={() => openEdit(item)}
                  >
                    <Cover
                      bookId={item.book.id}
                      hasCover={item.book.has_cover}
                      title={item.book.title}
                    />
                    <small>
                      {item.rating !== null
                        ? "💋".repeat(item.rating)
                        : t(STATUS_LABEL[item.status])}
                    </small>
                  </button>
                ))}
              </div>
            ) : (
              <ul className="shelf-list">
                {list.items.map((item) => (
                  <li key={item.book.id} className="card shelf-row">
                    <Cover
                      bookId={item.book.id}
                      hasCover={item.book.has_cover}
                      title={item.book.title}
                    />
                    <div className="shelf-row-info">
                      <h2>{item.book.title}</h2>
                      {item.book.author && <p className="shelf-author-line">{item.book.author}</p>}
                      <p className="shelf-meta">
                        <span className="shelf-status-badge">{t(STATUS_LABEL[item.status])}</span>
                        {item.rating !== null && (
                          <span aria-label={t("shelf-rating-value", { n: item.rating })}>
                            {"💋".repeat(item.rating)}
                          </span>
                        )}
                      </p>
                      {item.finished_on && (
                        <p className="shelf-meta">
                          {t("shelf-finished-date", {
                            date: formatDay(locale, item.finished_on),
                          })}
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      className="shelf-edit"
                      aria-label={t("shelf-open-edit", { title: item.book.title })}
                      onClick={() => openEdit(item)}
                    >
                      ✎
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {pages > 1 && (
              <div className="shelf-pager">
                <button
                  type="button"
                  className="btn"
                  disabled={page <= 1 || listLoading}
                  onClick={() => setPage((current) => Math.max(1, current - 1))}
                >
                  {t("shelf-pagination-prev")}
                </button>
                <span>{t("shelf-pagination-info", { page: list.page, pages })}</span>
                <button
                  type="button"
                  className="btn"
                  disabled={page >= pages || listLoading}
                  onClick={() => setPage((current) => Math.min(pages, current + 1))}
                >
                  {t("shelf-pagination-next")}
                </button>
              </div>
            )}
          </div>
        )}

        {!statsError && (
          <section className="card shelf-year" aria-label={t("shelf-year-title")}>
            <h2 className="handwritten shelf-year-heading">{t("shelf-year-title")}</h2>
            {stats === null ? (
              <p aria-busy="true">…</p>
            ) : stats.books_read === 0 ? (
              <p className="shelf-year-empty">{t("shelf-year-empty", { year: String(year) })}</p>
            ) : (
              <>
                <div className="shelf-chart" role="img" aria-label={t("shelf-chart-label")}>
                  {stats.monthly.map((count, index) => (
                    <span
                      key={index}
                      className={stats.best_month === index + 1 ? "bar peak" : "bar"}
                      style={{ height: `${maxMonthly ? (count / maxMonthly) * 100 : 0}%` }}
                    />
                  ))}
                </div>
                {stats.best_month !== null && (
                  <p className="shelf-best">
                    {t("shelf-year-best", {
                      month: monthName(locale, stats.best_month),
                      books: t("shelf-books-count", { count: stats.best_month_count }),
                    })}
                  </p>
                )}
              </>
            )}
          </section>
        )}
      </div>

      {editor && (
        <ShelfEditor
          key={editor.mode === "edit" ? `edit-${editor.item.book.id}` : "add"}
          item={editor.mode === "edit" ? editor.item : undefined}
          onClose={() => setEditor(null)}
          onSaved={() => {
            const mode = editor.mode;
            setEditor(null);
            if (mode === "add" && page !== 1) {
              setPage(1);
            } else if (mode === "edit" && list?.items.length === 1 && page > 1) {
              setPage((current) => Math.max(1, current - 1));
            } else {
              setReload((n) => n + 1);
            }
          }}
        />
      )}
    </main>
  );
}
