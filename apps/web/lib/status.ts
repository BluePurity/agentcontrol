/**
 * One status language for the whole dashboard. Pure (no React) so it is unit-testable;
 * icons live in components/status.tsx.
 */

export type Severity = "critical" | "warning" | "healthy" | "info";
export type FindingSeverity = Exclude<Severity, "healthy">;
export type FindingCategory = "security" | "reliability" | "policy" | "setup" | "data";

export interface SeverityToken {
  label: string;
  /** lower = worse */
  rank: number;
  /** solid colour (icon, dot, stripe) */
  solid: string;
  /** soft badge / chip */
  badge: string;
  /** left stripe on cards */
  stripe: string;
  /** tinted row / tile background */
  tint: string;
  text: string;
}

export const SEVERITY: Record<Severity, SeverityToken> = {
  critical: {
    label: "Needs fix",
    rank: 0,
    solid: "text-critical",
    badge: "bg-critical-soft text-critical-fg border-critical-line",
    stripe: "bg-critical",
    tint: "bg-critical-soft/70",
    text: "text-critical-fg",
  },
  warning: {
    label: "Needs attention",
    rank: 1,
    solid: "text-warning",
    badge: "bg-warning-soft text-warning-fg border-warning-line",
    stripe: "bg-warning",
    tint: "bg-warning-soft/70",
    text: "text-warning-fg",
  },
  info: {
    label: "FYI",
    rank: 2,
    solid: "text-info",
    badge: "bg-info-soft text-info-fg border-info-line",
    stripe: "bg-info",
    tint: "bg-info-soft/60",
    text: "text-info-fg",
  },
  healthy: {
    label: "Healthy",
    rank: 3,
    solid: "text-healthy",
    badge: "bg-healthy-soft text-healthy-fg border-healthy-line",
    stripe: "bg-healthy",
    tint: "bg-healthy-soft/60",
    text: "text-healthy-fg",
  },
};

/** Unknown / missing values fall back to `info` (never silently "healthy"). */
export function toSeverity(v: string | null | undefined): Severity {
  return v === "critical" || v === "warning" || v === "healthy" || v === "info" ? v : "info";
}

export function severityRank(v: string | null | undefined): number {
  return SEVERITY[toSeverity(v)].rank;
}

export function worst(values: readonly (string | null | undefined)[]): Severity {
  let best: Severity = "healthy";
  for (const v of values) {
    const s = toSeverity(v);
    if (SEVERITY[s].rank < SEVERITY[best].rank) best = s;
  }
  return best;
}

/** Stable sort, worst first. */
export function sortWorstFirst<T>(rows: readonly T[], status: (r: T) => string | null | undefined): T[] {
  return rows
    .map((r, i) => ({ r, i, k: severityRank(status(r)) }))
    .sort((a, b) => a.k - b.k || a.i - b.i)
    .map((x) => x.r);
}

// ------------------------------------------------------------------ nav badges --------
export const CATEGORY_PAGE: Record<FindingCategory, string> = {
  security: "/security",
  policy: "/policies",
  reliability: "/traces",
  data: "/overview",
  setup: "/settings",
};

export interface NavCount {
  critical: number;
  warning: number;
}

export interface FindingLike {
  severity: string;
  category: string;
}

/** Per-page counts of critical + warning findings (info never badges the nav). */
export function navCounts(findings: readonly FindingLike[] | undefined): Record<string, NavCount> {
  const out: Record<string, NavCount> = {};
  for (const f of findings ?? []) {
    if (f.severity !== "critical" && f.severity !== "warning") continue;
    const page = CATEGORY_PAGE[f.category as FindingCategory];
    if (!page) continue;
    const c = (out[page] ??= { critical: 0, warning: 0 });
    c[f.severity] += 1;
  }
  return out;
}

/** What a nav item shows: total of critical+warning, coloured by the worst. */
export function navBadge(c: NavCount | undefined): { count: number; severity: "critical" | "warning" } | null {
  if (!c || c.critical + c.warning === 0) return null;
  return { count: c.critical + c.warning, severity: c.critical ? "critical" : "warning" };
}

// ------------------------------------------------------------------ hrefs -------------
export const SCOPE_PARAMS = ["project", "env", "range"] as const;
export type ScopeQuery = Partial<Record<(typeof SCOPE_PARAMS)[number], string | null>>;

/**
 * Merge a finding's relative href (e.g. "/security?decision=WOULD_DENY" or "/policies#tools") with
 * the current project/env/range. Params already in the href win; the hash is preserved.
 * Anything that is not a same-origin relative path falls back to /overview.
 */
export function withScope(href: string, scope: ScopeQuery): string {
  const safe = href.startsWith("/") && !href.startsWith("//") && !href.startsWith("/\\") ? href : "/overview";
  const url = new URL(safe, "http://x");
  for (const k of SCOPE_PARAMS) {
    const v = scope[k];
    if (v && !url.searchParams.has(k)) url.searchParams.set(k, v);
  }
  const qs = url.searchParams.toString();
  return `${url.pathname}${qs ? `?${qs}` : ""}${url.hash}`;
}

// ------------------------------------------------------------------ tools -------------
/** Mirrors the backend's RISKY_TOOL heuristic (services/insights.py). */
export const RISKY_TOOL =
  /(pay|payment|refund|transfer|wire|charge|delete|remove|drop|destroy|purge|execute|exec|send|email|publish|deploy|grant|revoke|withdraw|approve|shell|sql|write)/i;

export function globMatch(pattern: string, value: string): boolean {
  const re = pattern.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".");
  return new RegExp(`^${re}$`).test(value);
}

export function isEffectivelyProtected(tool: { tool_key: string; protected: boolean }, patterns: readonly string[]): boolean {
  return tool.protected || patterns.some((p) => globMatch(p, tool.tool_key));
}

// ------------------------------------------------------------------ runs --------------
export interface RunLike {
  status: string | null;
  errors: number;
  denials: number;
  would_denials: number;
}

/** Row status for the traces list: red = failed, amber = blocked / would block. */
export function runHealth(r: RunLike): { status: "critical" | "warning" | "healthy"; reason: string } {
  if (r.status === "error" || r.errors > 0) {
    return { status: "critical", reason: r.errors ? `${r.errors} error event${r.errors === 1 ? "" : "s"}` : "Run failed" };
  }
  if (r.denials > 0) return { status: "warning", reason: `${r.denials} action${r.denials === 1 ? "" : "s"} blocked` };
  if (r.would_denials > 0) return { status: "warning", reason: `${r.would_denials} would be blocked (observe mode)` };
  return { status: "healthy", reason: "Completed without problems" };
}
