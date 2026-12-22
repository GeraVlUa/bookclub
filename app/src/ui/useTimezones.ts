import { useEffect, useState } from "react";
import { api } from "../api/client";

/** The server's time zone dictionary is the source of truth; this keeps forms usable if it
 * cannot be reached right now (the server still refuses anything it does not know). */
export const FALLBACK_TIMEZONES = ["UTC", "Europe/Kyiv", "Europe/Berlin"];

export function useTimezones(): string[] {
  const [zones, setZones] = useState<string[]>(FALLBACK_TIMEZONES);
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const { data } = await api.get("/api/timezones");
        if (!cancelled && Array.isArray(data) && data.length > 0 && data.every((z) => typeof z === "string")) {
          setZones(data);
        }
      } catch {
        // Keep the fallback; the server validates the final choice either way.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);
  return zones;
}
