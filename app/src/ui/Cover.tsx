import { useEffect, useState } from "react";
import { api } from "../api/client";

/**
 * A book's cover. This is the one way to show a cover anywhere in the app.
 *
 * Covers are session-gated and club-scoped: GET /api/covers/{id} needs the bearer token, which a
 * plain `<img src>` cannot send (it would get a 401 and a broken image). So the bytes are
 * fetched through the API client, turned into an object URL, and that URL is revoked again when
 * the component goes away or the book changes. While loading, when the book has no cover, and
 * when the fetch fails, a placeholder shows the title instead.
 *
 * Size and shape come from CSS (`.cover`), not from here, so each screen can place it.
 */
export function Cover({ bookId, hasCover, title }: { bookId: number; hasCover: boolean; title: string }) {
  // Remembers which book the URL belongs to, so a stale cover is never shown for another book
  // during the render between a prop change and the effect.
  const [loaded, setLoaded] = useState<{ bookId: number; url: string } | null>(null);

  useEffect(() => {
    if (!hasCover) return;
    let cancelled = false;
    let url: string | null = null;
    api
      .get("/api/covers/{book_id}", { params: { path: { book_id: bookId } }, parseAs: "blob" })
      .then(({ data }) => {
        if (cancelled || !data) return; // unmounted, changed book, or an error answer: placeholder
        url = URL.createObjectURL(data);
        setLoaded({ bookId, url });
      })
      .catch(() => {
        // Network failure: the placeholder stays, which is the right thing to show.
      });
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [bookId, hasCover]);

  if (hasCover && loaded?.bookId === bookId) {
    return <img className="cover" src={loaded.url} alt={title} />;
  }
  return (
    <div className="cover cover-placeholder">
      <span>{title}</span>
    </div>
  );
}
