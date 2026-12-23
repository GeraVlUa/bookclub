import { useEffect, useState } from "react";

/**
 * An object URL for a blob, or null while there is none. The URL is revoked when the blob
 * changes or the component goes away, and a URL that has been revoked is never returned: the
 * state is cleared in the same cleanup, and a URL is only returned for the blob it was made from.
 */
export function useObjectUrl(blob: Blob | null): string | null {
  const [made, setMade] = useState<{ blob: Blob; url: string } | null>(null);
  useEffect(() => {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    setMade({ blob, url });
    return () => {
      URL.revokeObjectURL(url);
      setMade(null);
    };
  }, [blob]);
  return blob && made?.blob === blob ? made.url : null;
}
