import { useEffect, useState } from "react";
import { api } from "../api/client";
import { useObjectUrl } from "./useObjectUrl";

/**
 * A book's cover. This is the one way to show a cover anywhere in the app.
 *
 * Covers are session-gated and club-scoped: GET /api/books/{id}/cover needs the bearer token, which a
 * plain `<img src>` cannot send (it would get a 401 and a broken image). So the bytes are
 * fetched through the API client and shown from an object URL (see useObjectUrl, which revokes
 * it). While loading, when the book has no cover, when the fetch fails and when the picture
 * cannot be decoded, a placeholder shows the title instead.
 *
 * Size and shape come from CSS (`.cover`), not from here, so each screen can place it.
 */
export function Cover({ bookId, hasCover, title }: { bookId: number; hasCover: boolean; title: string }) {
  // The bookId travels with the blob so a cover is never shown for another book.
  const [fetched, setFetched] = useState<{ bookId: number; blob: Blob } | null>(null);

  useEffect(() => {
    if (!hasCover) return;
    let cancelled = false;
    api
      .get("/api/books/{book_id}/cover", { params: { path: { book_id: bookId } }, parseAs: "blob" })
      .then(({ data }) => {
        if (!cancelled && data) setFetched({ bookId, blob: data }); // else: placeholder stays
      })
      .catch(() => {
        // Network failure: the placeholder stays, which is the right thing to show.
      });
    return () => {
      cancelled = true;
      setFetched(null); // a later return to this book must fetch again, not reuse a revoked URL
    };
  }, [bookId, hasCover]);

  const url = useObjectUrl(hasCover && fetched?.bookId === bookId ? fetched.blob : null);

  if (url) {
    return <img className="cover" src={url} alt={title} onError={() => setFetched(null)} />;
  }
  return (
    <div className="cover cover-placeholder">
      <span>{title}</span>
    </div>
  );
}
