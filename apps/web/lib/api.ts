/**
 * Typed browser client. Every call goes through the same-origin Next.js proxy
 * (/api/proxy/v1/...), which attaches the session token server-side.
 */

// ------------------------------------------------------------------ shared types ----
export type Role = "owner" | "admin" | "viewer";
export type EnforcementMode = "enforce" | "observe";
export type TimeRange = "1h" | "24h" | "7d" | "30d";
export const TIME_RANGES: TimeRange[] = ["1h", "24h", "7d", "30d"];
export type Decision = "ALLOW" | "DENY" | "WOULD_DENY";

export interface OrgSummary {
  id: string;
  name: string;
  role: Role;
}

export interface Me {
  user: { id: string; email: string };
  organizations: OrgSummary[];
}

export interface Environment {
  id: string;
  name: string;
  enforcement_mode: EnforcementMode;
  created_at: string | null;
}

export interface Project {
  id: string;
  organization_id: string;
  name: string;
  role: Role;
  policy_version: number;
  protected_tool_patterns: string[];
  allow_content_capture: boolean;
  created_at: string | null;
  environments: Environment[];
}

export interface Member {
  user_id: string;
  email: string;
  role: Role;
  pending: boolean;
  added_at: string;
}

export interface Onboarding {
  has_key: boolean;
  has_agents: boolean;
  has_policies: boolean;
  last_event_at: string | null;
  agents: number;
}

export type KeyScope = "ingest" | "policy:evaluate";

export interface ApiKey {
  id: string;
  name: string;
  key_prefix: string;
  environment_id: string;
  environment: string | null;
  scopes: KeyScope[];
  status: string;
  created_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
}

export interface CreatedApiKey extends ApiKey {
  /** Plaintext key, returned exactly once. */
  api_key: string;
}

export type AgentStatus = "observed" | "blocked";

export interface Agent {
  id: string;
  agent_uid: string;
  agent_path: string;
  display_name: string | null;
  environment_id: string;
  installation_id: string;
  framework: string | null;
  agent_type: string | null;
  model: string | null;
  status: AgentStatus | string;
  identity: "observed_via_sdk";
  verified: false;
  first_seen_at: string | null;
  last_seen_at: string | null;
}

export interface AgentListItem extends Agent {
  tool_count: number;
}

export type RelationType = "configured_sub_agent" | "runtime_handoff" | string;

export interface Relationship {
  parent_agent_id: string;
  child_agent_id: string;
  relation_type: RelationType;
  evidence_source: string | null;
  last_seen_at: string | null;
}

export interface AgentList {
  agents: AgentListItem[];
  relationships: Relationship[];
}

export interface RelatedAgent extends Agent {
  relation_type: RelationType;
  evidence_source: string | null;
}

export interface Tool {
  id: string;
  tool_key: string;
  display_name: string | null;
  kind: string | null;
  protected: boolean;
  action: string;
  resource_arg: string | null;
  discovered_at: string | null;
  last_seen_at: string | null;
}

export interface ToolListItem extends Tool {
  agent_count: number;
  /** tool is checked by the SDK in app code (Protect(...) or glob) */
  protected_in_sdk?: boolean;
}

export interface Policy {
  id: string;
  environment_id: string | null;
  agent_id: string | null;
  tool_key: string | null;
  action: string;
  resource_pattern: string | null;
  effect: "allow" | "deny";
  enabled: boolean;
  priority: number;
  description: string | null;
  version: number;
  created_by: string | null;
  updated_by: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface PolicyList {
  policy_version: number;
  policies: Policy[];
}

export interface PolicyInput {
  environment_id: string | null;
  agent_id: string | null;
  tool_key: string | null;
  action: string;
  resource_pattern: string | null;
  effect: "allow" | "deny";
  enabled: boolean;
  priority: number;
  description: string | null;
}

export interface PolicyRevision {
  version: number;
  project_policy_version: number;
  change_type: "create" | "update" | "delete" | string;
  snapshot: Partial<Policy>;
  changed_by: string | null;
  changed_by_email?: string | null;
  created_at: string | null;
}

export interface PolicyDecision {
  id: string;
  request_id: string;
  agent_id: string | null;
  agent_uid: string | null;
  agent_path: string | null;
  tool_key: string | null;
  action: string | null;
  resource_key_hash: string | null;
  decision: "ALLOW" | "DENY";
  reason_code: string | null;
  policy_id: string | null;
  policy_version: number | null;
  mode: EnforcementMode | string;
  enforced: boolean;
  trace_id: string | null;
  environment_id: string;
  created_at: string | null;
}

export interface DecisionPage {
  items: PolicyDecision[];
  next_before: string | null;
}

export interface AgentDetail {
  agent: Agent;
  parents: RelatedAgent[];
  children: RelatedAgent[];
  tools: Tool[];
  policies: Policy[];
  recent_decisions: PolicyDecision[];
}

export interface SecurityEvent {
  id: string;
  kind: string;
  key_prefix: string | null;
  details: Record<string, unknown> | null;
  created_at: string | null;
}

export interface AuditEntry {
  id: string;
  action: string;
  target_type: string | null;
  target_id: string | null;
  actor: string | null;
  details: Record<string, unknown> | null;
  created_at: string | null;
}

// ------------------------------------------------------------------ analytics -------
export interface Window {
  from: string;
  to: string;
  environment_id: string | null;
}

export interface OverviewTotals {
  runs: number;
  failed_runs: number;
  active_agents: number;
  tool_calls: number;
  tool_allowed: number;
  denials: number;
  would_denials: number;
  errors: number;
  model_calls: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number | null;
  model_calls_without_usage: number;
  last_event_at: string | null;
  events: number;
  error_rate: number;
  token_usage_available: boolean;
}

export interface LatencyStat {
  count: number;
  p50_ms: number | null;
  p95_ms: number | null;
}

export interface TimeseriesPoint {
  bucket: string;
  runs: number;
  tool_calls: number;
  denials: number;
  would_denials: number;
  errors: number;
  model_calls: number;
}

export interface Overview {
  window: Window;
  bucket: "hour" | "day";
  totals: OverviewTotals;
  latency: Partial<Record<"run" | "model" | "tool" | "agent", LatencyStat>>;
  timeseries: TimeseriesPoint[];
}

export interface RowHealth {
  status: "critical" | "warning" | "healthy";
  reason: string;
}

export interface AgentAnalyticsRow {
  agent_uid: string;
  agent_path: string | null;
  invocations: number;
  runs: number;
  tool_calls: number;
  denials: number;
  would_denials: number;
  errors: number;
  model_calls: number;
  input_tokens: number | null;
  output_tokens: number | null;
  p95_duration_ms: number | null;
  last_event_at: string | null;
  agent_id: string | null;
  display_name: string | null;
  status: string;
  health?: RowHealth;
}

export interface AgentAnalytics {
  window: Window;
  agents: AgentAnalyticsRow[];
}

export interface ToolAnalyticsRow {
  tool_name: string;
  calls: number;
  allowed: number;
  denials: number;
  would_denials: number;
  errors: number;
  p95_duration_ms: number | null;
  last_event_at: string | null;
  health?: RowHealth;
}

export interface ToolAnalytics {
  window: Window;
  tools: ToolAnalyticsRow[];
}

export interface EventRow {
  event_id: string;
  event_timestamp: string;
  ingested_at: string | null;
  environment_id: string | null;
  agent_uid: string | null;
  parent_agent_uid: string | null;
  root_run_id: string | null;
  trace_id: string | null;
  span_id: string | null;
  parent_span_id: string | null;
  event_type: string;
  tool_name: string | null;
  action: string | null;
  decision: Decision | null;
  reason_code: string | null;
  status: string | null;
  model_name: string | null;
  duration_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  estimated_cost_usd: number | null;
  error_type: string | null;
  attributes_json: Record<string, unknown> | null;
}

export interface EventPage {
  window: Window;
  items: EventRow[];
  next_cursor: string | null;
}

export interface RunRow {
  trace_id: string;
  root_run_id: string | null;
  started_at: string;
  duration_ms: number | null;
  status: string | null;
  root_agent_path: string | null;
  agents: number;
  tool_calls: number;
  denials: number;
  would_denials: number;
  errors: number;
}

export interface RunList {
  window: Window;
  runs: RunRow[];
}

export interface TraceDetail {
  window: Window;
  trace_id: string;
  events: EventRow[];
}

export type InsightStatus = "critical" | "warning" | "healthy";
export type FindingSeverity = "critical" | "warning" | "info";
export type FindingCategory = "security" | "reliability" | "policy" | "setup" | "data";

export interface Finding {
  id: string;
  severity: FindingSeverity;
  category: FindingCategory;
  title: string;
  detail: string;
  count: number | null;
  items: string[];
  action: { label: string; href: string };
}

export interface InsightCheck {
  id: string;
  label: string;
  status: "pass" | "fail";
}

export interface Insights {
  window: Window;
  status: InsightStatus;
  headline: string;
  counts: Record<FindingSeverity, number>;
  findings: Finding[];
  checks: InsightCheck[];
  generated_at: string;
}

// ------------------------------------------------------------------ client ----------
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly requestId: string | null;

  constructor(status: number, detail: string, requestId: string | null) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.requestId = requestId;
  }
}

type Query = Record<string, string | number | boolean | null | undefined>;

export function buildPath(path: string, query?: Query): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return `/api/proxy/v1/${path.replace(/^\/+/, "")}${s ? `?${s}` : ""}`;
}

function formatDetail(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) {
      return d
        .map((x) => {
          const loc = Array.isArray(x?.loc) ? x.loc.filter((p: unknown) => p !== "body").join(".") : "";
          return loc ? `${loc}: ${x?.msg ?? "invalid"}` : String(x?.msg ?? "invalid");
        })
        .join("; ");
    }
  }
  return `Request failed (HTTP ${status})`;
}

function redirectToLogin() {
  if (typeof window === "undefined" || window.location.pathname.startsWith("/login")) return;
  const next = window.location.pathname + window.location.search;
  // Full reload on purpose: the session is gone, so drop all client state.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign(`/login?next=${encodeURIComponent(next)}`);
}

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, {
      method,
      headers: body !== undefined ? { "content-type": "application/json", accept: "application/json" } : { accept: "application/json" },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "Network error: could not reach the dashboard server", null);
  }
  const requestId = res.headers.get("x-request-id");
  if (res.status === 204) return undefined as T;
  let parsed: unknown = null;
  const text = await res.text();
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }
  if (!res.ok) {
    if (res.status === 401) redirectToLogin();
    const rid = requestId ?? ((parsed as { request_id?: string } | null)?.request_id ?? null);
    throw new ApiError(res.status, formatDetail(parsed, res.status), rid);
  }
  return parsed as T;
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>("GET", buildPath(path, query)),
  post: <T>(path: string, body?: unknown) => request<T>("POST", buildPath(path), body ?? {}),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", buildPath(path), body),
  del: (path: string) => request<void>("DELETE", buildPath(path)),
};

/** SWR fetcher: key is a full proxy URL produced by buildPath. */
export const swrFetcher = <T>(url: string) => request<T>("GET", url);

// ------------------------------------------------------------------ endpoints -------
const P = (projectId: string) => `projects/${encodeURIComponent(projectId)}`;

export const endpoints = {
  me: () => buildPath("me"),
  orgProjects: (orgId: string) => buildPath(`organizations/${encodeURIComponent(orgId)}/projects`),
  members: (orgId: string) => buildPath(`organizations/${encodeURIComponent(orgId)}/members`),
  project: (pid: string) => buildPath(P(pid)),
  onboarding: (pid: string) => buildPath(`${P(pid)}/onboarding`),
  keys: (pid: string) => buildPath(`${P(pid)}/keys`),
  agents: (pid: string, environmentId?: string | null) => buildPath(`${P(pid)}/agents`, { environment_id: environmentId }),
  agent: (pid: string, agentId: string) => buildPath(`${P(pid)}/agents/${encodeURIComponent(agentId)}`),
  tools: (pid: string) => buildPath(`${P(pid)}/tools`),
  policies: (pid: string) => buildPath(`${P(pid)}/policies`),
  policyRevisions: (pid: string, policyId: string) => buildPath(`${P(pid)}/policies/${encodeURIComponent(policyId)}/revisions`),
  decisions: (pid: string, q: { decision?: "ALLOW" | "DENY"; environment_id?: string | null; before?: string | null; limit?: number }) =>
    buildPath(`${P(pid)}/decisions`, q),
  securityEvents: (pid: string) => buildPath(`${P(pid)}/security-events`),
  auditLog: (pid: string) => buildPath(`${P(pid)}/audit-log`),
  analytics: (
    pid: string,
    kind: "overview" | "agents" | "tools" | "events" | "runs",
    q: { range: TimeRange; environment_id?: string | null } & Query,
  ) => buildPath(`${P(pid)}/analytics/${kind}`, q),
  insights: (pid: string, q: { range: TimeRange; environment_id?: string | null }) => buildPath(`${P(pid)}/insights`, q),
  trace: (pid: string, traceId: string, q: { range: TimeRange; environment_id?: string | null }) =>
    buildPath(`${P(pid)}/traces/${encodeURIComponent(traceId)}`, q),
};

/** Path builders for mutations (relative to /v1). */
export const paths = {
  orgs: () => "organizations",
  orgProjects: (orgId: string) => `organizations/${orgId}/projects`,
  members: (orgId: string) => `organizations/${orgId}/members`,
  member: (orgId: string, userId: string) => `organizations/${orgId}/members/${userId}`,
  project: (pid: string) => P(pid),
  environments: (pid: string) => `${P(pid)}/environments`,
  environment: (pid: string, envId: string) => `${P(pid)}/environments/${envId}`,
  keys: (pid: string) => `${P(pid)}/keys`,
  revokeKey: (pid: string, keyId: string) => `${P(pid)}/keys/${keyId}/revoke`,
  agent: (pid: string, agentId: string) => `${P(pid)}/agents/${agentId}`,
  tool: (pid: string, toolId: string) => `${P(pid)}/tools/${toolId}`,
  policies: (pid: string) => `${P(pid)}/policies`,
  policy: (pid: string, policyId: string) => `${P(pid)}/policies/${policyId}`,
};
