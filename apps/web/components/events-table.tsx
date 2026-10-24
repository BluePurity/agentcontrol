"use client";

import Link from "next/link";
import { DecisionBadge } from "@/components/agent-badges";
import { Timestamp } from "@/components/common";
import { StatusBadge } from "@/components/status";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { EventRow } from "@/lib/api";
import { formatMs, shortId } from "@/lib/format";
import { useScope } from "@/lib/scope";
import { cn } from "@/lib/utils";

const ERROR_STATUSES = new Set(["error", "error_result", "cancelled"]);

/** Plain-language names for event types; the raw type stays visible in mono. */
export const EVENT_LABEL: Record<string, string> = {
  run_started: "Run started",
  run_finished: "Run finished",
  agent_started: "Agent started",
  agent_finished: "Agent finished",
  agent_handoff: "Handoff",
  model_started: "Model call",
  model_finished: "Model reply",
  tool_requested: "Tool requested",
  tool_allowed: "Tool allowed",
  tool_denied: "Tool blocked",
  tool_finished: "Tool finished",
  error: "Error",
  agent_discovered: "Agent discovered",
  sdk_health: "SDK health",
};

/** Metadata-only event list. Never renders attribute payloads (no prompt/response bodies). */
export function EventsTable({ items, empty, showAgent = false }: { items: EventRow[]; empty: string; showAgent?: boolean }) {
  const { href } = useScope();
  if (items.length === 0) return <p className="p-4 text-sm text-muted-foreground">{empty}</p>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="pl-4">When</TableHead>
          <TableHead>What happened</TableHead>
          {showAgent && <TableHead>Agent</TableHead>}
          <TableHead>Tool / model</TableHead>
          <TableHead>Policy</TableHead>
          <TableHead>Result</TableHead>
          <TableHead className="text-right">Duration</TableHead>
          <TableHead className="pr-4">Trace</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((e) => {
          const failed = (e.status && ERROR_STATUSES.has(e.status)) || e.event_type === "error";
          return (
            <TableRow
              key={e.event_id}
              className={cn(
                failed && "bg-critical-soft/50",
                e.decision === "DENY" && "bg-critical-soft/50",
                e.decision === "WOULD_DENY" && "bg-warning-soft/60",
              )}
            >
              <TableCell className="pl-4">
                <Timestamp value={e.event_timestamp} relative />
              </TableCell>
              <TableCell>
                {EVENT_LABEL[e.event_type] ?? e.event_type}
                <div className="font-mono text-[11px] text-muted-foreground">{e.event_type}</div>
              </TableCell>
              {showAgent && (
                <TableCell className="font-mono text-xs">
                  {(e.attributes_json?.agent_path as string | undefined) ?? shortId(e.agent_uid, 12)}
                </TableCell>
              )}
              <TableCell className="font-mono text-xs">
                {e.tool_name ?? e.model_name ?? "—"}
                {e.action && e.action !== e.tool_name && <div className="text-muted-foreground">{e.action}</div>}
              </TableCell>
              <TableCell>
                {e.decision ? <DecisionBadge decision={e.decision} /> : <span className="text-muted-foreground">—</span>}
                {e.reason_code && <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">{e.reason_code}</div>}
              </TableCell>
              <TableCell>
                {failed ? (
                  <StatusBadge status="critical" label={e.error_type ?? e.status ?? "error"} />
                ) : e.status ? (
                  <Badge variant="secondary">{e.status}</Badge>
                ) : (
                  <span className="text-muted-foreground">—</span>
                )}
              </TableCell>
              <TableCell className="text-right tabular-nums">{formatMs(e.duration_ms)}</TableCell>
              <TableCell className="pr-4 font-mono text-xs">
                {e.trace_id ? (
                  <Link className="text-primary underline-offset-4 hover:underline" href={href(`/traces/${e.trace_id}`)}>
                    {shortId(e.trace_id)}
                  </Link>
                ) : (
                  "—"
                )}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
