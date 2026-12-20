const clamp = (n: number) => Math.min(100, Math.max(0, n));

/**
 * A track with the fill at `pct` and, when the group has made any progress, a tick at `pacePct`:
 * where the club is, against where she is. A pace of zero means nobody has started, so there is
 * nothing to point at and no tick is drawn. Both marks are positioned by percentage, never by
 * pixels, so the bar takes whatever width its row gives it.
 */
export function ProgressBar({ pct, pacePct }: { pct: number; pacePct: number }) {
  return (
    <span className="bar" aria-hidden="true">
      <span className="bar-fill" data-testid="bar-fill" style={{ width: `${clamp(pct)}%` }} />
      {pacePct > 0 && <span className="pace-tick" data-testid="pace-tick" style={{ left: `${clamp(pacePct)}%` }} />}
    </span>
  );
}
