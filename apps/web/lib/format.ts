/** Formatting helpers. API timestamps are UTC ISO strings; we render local time. */

export function parseTs(v: string | null | undefined): Date | null {
  if (!v) return null;
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatLocal(v: string | null | undefined, opts: { seconds?: boolean } = {}): string {
  const d = parseTs(v);
  if (!d) return "—";
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: opts.seconds ? "2-digit" : undefined,
  });
}

export function formatUtc(v: string | null | undefined): string {
  const d = parseTs(v);
  return d ? d.toISOString().replace("T", " ").replace(/\.\d+Z$/, "Z") : "";
}

export function formatRelative(v: string | null | undefined, now = Date.now()): string {
  const d = parseTs(v);
  if (!d) return "never";
  const s = Math.round((now - d.getTime()) / 1000);
  if (s < 0) return "just now";
  if (s < 60) return `${s}s ago`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60);
  if (h < 48) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}

export function formatNumber(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return new Intl.NumberFormat(undefined, { notation: v >= 100_000 ? "compact" : "standard", maximumFractionDigits: 1 }).format(v);
}

export function formatPercent(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return `${(v * 100).toFixed(v < 0.1 ? 2 : 1)}%`;
}

export function formatMs(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (v < 1) return `${v.toFixed(2)} ms`;
  if (v < 1000) return `${Math.round(v)} ms`;
  if (v < 60_000) return `${(v / 1000).toFixed(2)} s`;
  return `${(v / 60_000).toFixed(1)} min`;
}

export function shortId(v: string | null | undefined, n = 8): string {
  if (!v) return "—";
  return v.length > n + 2 ? `${v.slice(0, n)}…` : v;
}
