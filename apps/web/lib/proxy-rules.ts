/**
 * Pure, framework-free rules for the dashboard's server-side API proxy.
 * Kept separate from the route handler so they are unit-testable.
 */

export const SESSION_COOKIE = "ac_session";

/** Second-level `v1/<segment>` routes that must never be reachable from the browser. */
const BLOCKED_V1_SEGMENTS = new Set([
  "events", // SDK ingest
  "discovery", // SDK discovery sync
  "policy", // SDK policy evaluation
  "sdk", // SDK config
  "auth", // dev-login mints tokens; only the session route may call it
]);

/** Characters allowed in a single (already decoded) path segment. */
const SEGMENT_RE = /^[A-Za-z0-9._~:@-]+$/;

/**
 * Validate the catch-all segments and return the upstream path (e.g. `v1/me`), or null
 * when the path is not allowed. Only `v1/...` dashboard routes pass.
 */
export function resolveProxyPath(segments: readonly string[] | undefined): string | null {
  if (!segments || segments.length < 2) return null;
  for (const s of segments) {
    if (!s || s === "." || s === ".." || !SEGMENT_RE.test(s)) return null;
  }
  if (segments[0] !== "v1") return null;
  if (BLOCKED_V1_SEGMENTS.has(segments[1].toLowerCase())) return null;
  return segments.join("/");
}

export function isAllowedProxyPath(segments: readonly string[] | undefined): boolean {
  return resolveProxyPath(segments) !== null;
}

export const ALLOWED_METHODS = new Set(["GET", "POST", "PATCH", "DELETE"]);

export function isMutatingMethod(method: string): boolean {
  return !["GET", "HEAD", "OPTIONS"].includes(method.toUpperCase());
}

/** True when the Origin header is an http(s) origin whose host equals the request host. */
export function originMatchesHost(origin: string | null | undefined, host: string | null | undefined): boolean {
  if (!origin || !host || origin === "null") return false;
  let url: URL;
  try {
    url = new URL(origin);
  } catch {
    return false;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return false;
  if (url.pathname !== "/" || url.search || url.hash || url.username || url.password) return false;
  return url.host.toLowerCase() === host.trim().toLowerCase();
}

export interface CsrfInput {
  method: string;
  origin: string | null;
  host: string | null;
  /** First value of X-Forwarded-Host, when running behind a trusted proxy (Cloud Run / LB). */
  forwardedHost?: string | null;
}

/**
 * CSRF guard: safe methods always pass; mutating methods need an Origin that matches the
 * host the browser addressed. Requests without an Origin are rejected.
 */
export function passesCsrfCheck({ method, origin, host, forwardedHost }: CsrfInput): boolean {
  if (!isMutatingMethod(method)) return true;
  const effectiveHost = forwardedHost?.split(",")[0]?.trim() || host;
  return originMatchesHost(origin, effectiveHost);
}

/** Request headers forwarded upstream (lower-case). Cookies and auth are never forwarded. */
export const FORWARD_REQUEST_HEADERS = ["accept", "content-type", "x-request-id"] as const;
/** Response headers passed back to the browser (lower-case). set-cookie is never passed. */
export const FORWARD_RESPONSE_HEADERS = ["content-type", "x-request-id"] as const;

export function pickHeaders(source: Headers, allow: readonly string[]): Headers {
  const out = new Headers();
  for (const name of allow) {
    const v = source.get(name);
    if (v !== null) out.set(name, v);
  }
  return out;
}

/** Seconds until a JWT's `exp`, capped; falls back to `fallback` for non-JWT tokens. */
export function tokenMaxAge(token: string, nowMs: number, fallback = 3600, cap = 12 * 3600): number {
  const parts = token.split(".");
  if (parts.length !== 3) return fallback;
  try {
    const json = JSON.parse(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")));
    if (typeof json.exp !== "number") return fallback;
    const s = Math.floor(json.exp - nowMs / 1000);
    return Math.max(0, Math.min(cap, s));
  } catch {
    return fallback;
  }
}

/** Post-login redirect target: same-origin absolute paths only (prevents open redirects). */
export function safeNextPath(next: string | null | undefined): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\") || next.startsWith("/login")) {
    return "/overview";
  }
  return next;
}
