import { describe, expect, it } from "vitest";
import { buildTraceTree, type TraceEventInput } from "@/lib/trace-tree";

let n = 0;
function ev(partial: Partial<TraceEventInput> & Pick<TraceEventInput, "event_type" | "event_timestamp">): TraceEventInput {
  n += 1;
  return { event_id: `e${n}`, span_id: null, parent_span_id: null, ...partial };
}

const T = (ms: number) => new Date(Date.UTC(2026, 9, 24, 10, 0, 0) + ms).toISOString();

describe("buildTraceTree", () => {
  const events: TraceEventInput[] = [
    ev({ event_type: "run_started", event_timestamp: T(0), span_id: "run", attributes_json: { agent_path: "root" } }),
    ev({ event_type: "agent_started", event_timestamp: T(5), span_id: "a1", parent_span_id: "run", agent_uid: "root" }),
    ev({ event_type: "model_started", event_timestamp: T(10), span_id: "m1", parent_span_id: "a1" }),
    ev({ event_type: "model_finished", event_timestamp: T(110), span_id: "m1", parent_span_id: "a1", model_name: "gemini", duration_ms: 100 }),
    ev({ event_type: "agent_started", event_timestamp: T(120), span_id: "a2", parent_span_id: "a1", agent_uid: "payments" }),
    ev({ event_type: "tool_requested", event_timestamp: T(130), span_id: "t1", parent_span_id: "a2", tool_name: "pay", status: "requested" }),
    ev({ event_type: "tool_denied", event_timestamp: T(131), span_id: "t1", parent_span_id: "a2", tool_name: "pay", decision: "DENY", reason_code: "NO_RULE" }),
    ev({ event_type: "tool_requested", event_timestamp: T(140), span_id: "t2", parent_span_id: "a2", tool_name: "refund", status: "requested" }),
    ev({ event_type: "tool_denied", event_timestamp: T(141), span_id: "t2", parent_span_id: "a2", tool_name: "refund", decision: "WOULD_DENY" }),
    ev({ event_type: "tool_finished", event_timestamp: T(160), span_id: "t2", parent_span_id: "a2", tool_name: "refund", duration_ms: 20, status: "ok" }),
    ev({ event_type: "agent_finished", event_timestamp: T(200), span_id: "a2", parent_span_id: "a1", duration_ms: 80 }),
    ev({ event_type: "agent_finished", event_timestamp: T(210), span_id: "a1", parent_span_id: "run", duration_ms: 205 }),
    ev({ event_type: "run_finished", event_timestamp: T(220), span_id: "run", duration_ms: 220, status: "ok" }),
  ];

  it("nests spans by parent_span_id and orders depth-first", () => {
    const tree = buildTraceTree(events);
    expect(tree.roots.map((s) => s.spanId)).toEqual(["run"]);
    expect(tree.flat.map((s) => [s.spanId, s.depth])).toEqual([
      ["run", 0],
      ["a1", 1],
      ["m1", 2],
      ["a2", 2],
      ["t1", 3],
      ["t2", 3],
    ]);
  });

  it("collapses events of one span and derives kind, name and durations", () => {
    const tree = buildTraceTree(events);
    const m1 = tree.flat.find((s) => s.spanId === "m1")!;
    expect(m1.kind).toBe("model");
    expect(m1.name).toBe("gemini");
    expect(m1.events).toHaveLength(2);
    expect(m1.durationMs).toBe(100);
    expect(m1.endMs! - m1.startMs).toBe(100);
    const run = tree.flat.find((s) => s.spanId === "run")!;
    expect(run.name).toBe("root");
    expect(tree.endMs - tree.startMs).toBe(220);
  });

  it("marks denied, would-deny and unfinished spans", () => {
    const tree = buildTraceTree(events);
    const t1 = tree.flat.find((s) => s.spanId === "t1")!;
    const t2 = tree.flat.find((s) => s.spanId === "t2")!;
    expect(t1.state).toBe("denied");
    expect(t1.reasonCode).toBe("NO_RULE");
    expect(t1.endMs).toBeNull();
    expect(t2.state).toBe("would_deny");
    expect(t2.durationMs).toBe(20);
  });

  it("is order-independent for out-of-order delivery", () => {
    const shuffled = [...events].reverse();
    const tree = buildTraceTree(shuffled);
    expect(tree.flat.map((s) => s.spanId)).toEqual(["run", "a1", "m1", "a2", "t1", "t2"]);
  });

  it("keeps spans whose parent is outside the window as flagged roots", () => {
    const tree = buildTraceTree([
      ev({ event_type: "tool_requested", event_timestamp: T(0), span_id: "x", parent_span_id: "gone" }),
      ev({ event_type: "error", event_timestamp: T(1), span_id: null, parent_span_id: "x", error_type: "Boom" }),
    ]);
    expect(tree.roots).toHaveLength(1);
    expect(tree.roots[0].missingParent).toBe(true);
    const err = tree.flat[1];
    expect(err.depth).toBe(1);
    expect(err.kind).toBe("event");
    expect(err.state).toBe("error");
  });

  it("survives parent cycles without dropping spans", () => {
    const tree = buildTraceTree([
      ev({ event_type: "agent_started", event_timestamp: T(0), span_id: "a", parent_span_id: "b" }),
      ev({ event_type: "agent_started", event_timestamp: T(1), span_id: "b", parent_span_id: "a" }),
    ]);
    expect(tree.flat.map((s) => s.spanId).sort()).toEqual(["a", "b"]);
  });

  it("handles an empty trace", () => {
    const tree = buildTraceTree([]);
    expect(tree.flat).toEqual([]);
    expect(tree.startMs).toBe(0);
  });
});
