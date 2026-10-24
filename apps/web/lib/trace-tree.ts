/**
 * Builds a span tree for the trace waterfall from flat analytics events.
 * Pure: no React, no fetch. Events sharing a span_id (e.g. tool_requested / tool_denied /
 * tool_finished) collapse into one span; nesting follows parent_span_id.
 */

export interface TraceEventInput {
  event_id: string;
  event_timestamp: string;
  event_type: string;
  span_id: string | null;
  parent_span_id: string | null;
  agent_uid?: string | null;
  tool_name?: string | null;
  model_name?: string | null;
  action?: string | null;
  decision?: string | null;
  reason_code?: string | null;
  status?: string | null;
  duration_ms?: number | null;
  error_type?: string | null;
  attributes_json?: Record<string, unknown> | string | null;
}

export type SpanKind = "run" | "agent" | "model" | "tool" | "event";
/** Ordered by severity (later wins). */
export type SpanState = "ok" | "running" | "would_deny" | "error" | "denied";

const SEVERITY: Record<SpanState, number> = { ok: 0, running: 1, would_deny: 2, error: 3, denied: 4 };
const ERROR_STATUSES = new Set(["error", "error_result", "cancelled"]);

export interface TraceSpan<E extends TraceEventInput = TraceEventInput> {
  spanId: string;
  parentSpanId: string | null;
  /** true when parent_span_id points at a span that is not in this trace window */
  missingParent: boolean;
  kind: SpanKind;
  name: string;
  agentUid: string | null;
  startMs: number;
  endMs: number | null;
  durationMs: number | null;
  state: SpanState;
  decision: string | null;
  reasonCode: string | null;
  events: E[];
  children: TraceSpan<E>[];
  depth: number;
}

export interface TraceTree<E extends TraceEventInput = TraceEventInput> {
  roots: TraceSpan<E>[];
  /** Depth-first order, for rendering rows. */
  flat: TraceSpan<E>[];
  startMs: number;
  endMs: number;
}

function kindOf(eventType: string): SpanKind {
  const prefix = eventType.split("_")[0];
  return prefix === "run" || prefix === "agent" || prefix === "model" || prefix === "tool" ? prefix : "event";
}

function attr(e: TraceEventInput, key: string): string | null {
  const a = e.attributes_json;
  if (!a || typeof a !== "object") return null;
  const v = a[key];
  return typeof v === "string" ? v : null;
}

function stateOf(e: TraceEventInput): SpanState {
  if (e.event_type === "tool_denied" || e.decision) {
    if (e.decision === "DENY") return "denied";
    if (e.decision === "WOULD_DENY") return "would_deny";
  }
  if (e.event_type === "error" || (e.status && ERROR_STATUSES.has(e.status))) return "error";
  if (e.status === "running" || e.status === "requested") return "running";
  return "ok";
}

function nameOf(span: TraceSpan, e: TraceEventInput): string {
  switch (span.kind) {
    case "tool":
      return e.tool_name || e.action || span.name;
    case "model":
      return e.model_name || span.name;
    case "run":
    case "agent":
      return attr(e, "agent_path") || e.agent_uid || span.name;
    default:
      return e.event_type;
  }
}

export function buildTraceTree<E extends TraceEventInput>(events: readonly E[]): TraceTree<E> {
  const spans = new Map<string, TraceSpan<E>>();
  const order: string[] = [];

  for (const e of events) {
    const ts = Date.parse(e.event_timestamp);
    if (Number.isNaN(ts)) continue;
    const id = e.span_id || `event:${e.event_id}`;
    let span = spans.get(id);
    if (!span) {
      span = {
        spanId: id,
        parentSpanId: null,
        missingParent: false,
        kind: e.span_id ? kindOf(e.event_type) : "event",
        name: e.event_type,
        agentUid: e.agent_uid ?? null,
        startMs: ts,
        endMs: null,
        durationMs: null,
        state: "ok",
        decision: null,
        reasonCode: null,
        events: [],
        children: [],
        depth: 0,
      };
      spans.set(id, span);
      order.push(id);
    }
    span.events.push(e);
    if (span.kind === "event" && e.span_id) span.kind = kindOf(e.event_type);
    if (!span.parentSpanId && e.parent_span_id && e.parent_span_id !== id) span.parentSpanId = e.parent_span_id;
    if (!span.agentUid && e.agent_uid) span.agentUid = e.agent_uid;
    if (span.name === e.event_type || span.name === span.events[0].event_type) span.name = nameOf(span, e);
    span.startMs = Math.min(span.startMs, ts);

    if (e.event_type.endsWith("_finished")) {
      if (typeof e.duration_ms === "number" && e.duration_ms >= 0) {
        span.durationMs = e.duration_ms;
        span.startMs = Math.min(span.startMs, ts - e.duration_ms);
      }
      span.endMs = Math.max(span.endMs ?? ts, ts);
    }
    if (e.decision) span.decision = e.decision;
    if (e.reason_code) span.reasonCode = e.reason_code;
    const s = stateOf(e);
    if (SEVERITY[s] > SEVERITY[span.state]) span.state = s;
  }

  for (const span of spans.values()) {
    if (span.endMs !== null && span.durationMs === null) span.durationMs = span.endMs - span.startMs;
    if (span.kind === "event" && span.endMs === null) {
      span.endMs = span.startMs;
      span.durationMs = 0;
    }
    // A finished span is no longer "running".
    if (span.state === "running" && span.endMs !== null) span.state = "ok";
  }

  const roots: TraceSpan<E>[] = [];
  for (const id of order) {
    const span = spans.get(id)!;
    const parent = span.parentSpanId ? spans.get(span.parentSpanId) : undefined;
    if (parent && parent !== span) parent.children.push(span);
    else {
      if (span.parentSpanId) span.missingParent = true;
      roots.push(span);
    }
  }

  const byStart = (a: TraceSpan<E>, b: TraceSpan<E>) => a.startMs - b.startMs;
  const flat: TraceSpan<E>[] = [];
  const visited = new Set<string>();
  const walk = (span: TraceSpan<E>, depth: number) => {
    if (visited.has(span.spanId)) return; // cycle guard
    visited.add(span.spanId);
    span.depth = depth;
    flat.push(span);
    span.children.sort(byStart);
    for (const c of span.children) walk(c, depth + 1);
  };
  roots.sort(byStart);
  for (const r of roots) walk(r, 0);
  // Spans only reachable through a parent cycle: surface them as roots instead of dropping them.
  for (const id of order) {
    const span = spans.get(id)!;
    if (!visited.has(id)) {
      span.missingParent = true;
      roots.push(span);
      walk(span, 0);
    }
  }

  let startMs = Infinity;
  let endMs = -Infinity;
  for (const s of flat) {
    startMs = Math.min(startMs, s.startMs);
    endMs = Math.max(endMs, s.endMs ?? s.startMs);
  }
  if (!flat.length) startMs = endMs = 0;
  return { roots, flat, startMs, endMs };
}
