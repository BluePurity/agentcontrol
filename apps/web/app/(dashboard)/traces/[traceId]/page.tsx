"use client";

import { ArrowLeft, Bot, Cpu, Dot, Play, Wrench } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { type ReactNode, useMemo, useState } from "react";
import { DecisionBadge } from "@/components/agent-badges";
import { CopyButton, ErrorNotice, PageHeader, Timestamp } from "@/components/common";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn as cx } from "@/lib/utils";
import { type EventRow, type TraceDetail, endpoints } from "@/lib/api";
import { formatMs, formatNumber } from "@/lib/format";
import { useApi, useScope } from "@/lib/scope";
import { type SpanKind, type SpanState, type TraceSpan, buildTraceTree } from "@/lib/trace-tree";

const KIND_ICON: Record<SpanKind, ReactNode> = {
  run: <Play className="size-3.5" aria-hidden />,
  agent: <Bot className="size-3.5" aria-hidden />,
  model: <Cpu className="size-3.5" aria-hidden />,
  tool: <Wrench className="size-3.5" aria-hidden />,
  event: <Dot className="size-3.5" aria-hidden />,
};

const BAR: Record<SpanState, string> = {
  ok: "bg-[var(--series-1)]/75",
  running: "bg-muted-foreground/40",
  would_deny: "bg-warning",
  error: "bg-critical",
  denied: "bg-critical",
};

const STATE_LABEL: Record<SpanState, string> = {
  ok: "ok",
  running: "unfinished",
  would_deny: "would be blocked (observe mode, not blocked)",
  error: "error",
  denied: "blocked",
};

export default function TraceDetailPage() {
  const { traceId } = useParams<{ traceId: string }>();
  const { project, envId, range, href, setScope } = useScope();
  const trace = useApi<TraceDetail>(endpoints.trace(project.id, traceId, { range, environment_id: envId }));
  const tree = useMemo(() => buildTraceTree<EventRow>(trace.data?.events ?? []), [trace.data]);
  const [selected, setSelected] = useState<string | null>(null);

  const back = (
    <Link href={href("/traces")} className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-fg">
      <ArrowLeft className="size-4" aria-hidden /> Traces
    </Link>
  );

  if (trace.error) {
    return (
      <>
        {back}
        <ErrorNotice error={trace.error} title={trace.error.status === 404 ? "Trace not found in this time window" : "Couldn't load trace"} />
        {trace.error.status === 404 && range !== "30d" && (
          <Button variant="link" onClick={() => setScope({ range: "30d" })}>
            Search the last 30 days
          </Button>
        )}
      </>
    );
  }
  if (!trace.data) {
    return (
      <>
        {back}
        <Skeleton className="mb-4 h-24" />
        <Skeleton className="h-96" />
      </>
    );
  }

  const events = trace.data.events;
  const rootRunIds = [...new Set(events.map((e) => e.root_run_id).filter(Boolean))] as string[];
  const total = Math.max(tree.endMs - tree.startMs, 1);
  const sel = tree.flat.find((s) => s.spanId === selected) ?? null;
  const counts = {
    denied: tree.flat.filter((s) => s.state === "denied").length,
    would: tree.flat.filter((s) => s.state === "would_deny").length,
    errors: tree.flat.filter((s) => s.state === "error").length,
  };

  return (
    <>
      {back}
      <PageHeader
        title="Trace"
        description={
          <span>
            Started <Timestamp value={new Date(tree.startMs).toISOString()} seconds /> · {formatMs(tree.endMs - tree.startMs)} ·{" "}
            {formatNumber(tree.flat.length)} spans · {formatNumber(events.length)} events
          </span>
        }
        actions={
          <span className="inline-flex flex-wrap gap-1">
            {counts.denied > 0 && <StatusBadge status="critical" label={`${counts.denied} blocked`} />}
            {counts.would > 0 && <StatusBadge status="warning" label={`${counts.would} would block`} />}
            {counts.errors > 0 && <StatusBadge status="critical" label={`${counts.errors} errors`} />}
            {counts.denied + counts.would + counts.errors === 0 && <StatusBadge status="healthy" label="No problems" />}
          </span>
        }
      />

      <Card className="mb-4">
        <CardHeader>
          <CardTitle>Correlation ids</CardTitle>
          <CardDescription>Use these to find the same run in your own logs.</CardDescription>
        </CardHeader>
        <CardContent>
        <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[max-content_1fr]">
          <dt className="text-muted-foreground">trace_id</dt>
          <dd className="flex flex-wrap items-center gap-2">
            <code className="break-all font-mono text-xs">{trace.data.trace_id}</code>
            <CopyButton text={trace.data.trace_id} label="Copy" />
          </dd>
          <dt className="text-muted-foreground">root_run_id</dt>
          <dd className="font-mono text-xs break-all">{rootRunIds.length ? rootRunIds.join(", ") : "—"}</dd>
          <dt className="text-muted-foreground">Content</dt>
          <dd className="text-xs text-muted-foreground">Metadata only — prompt and response bodies are not collected or displayed.</dd>
        </dl>
        </CardContent>
      </Card>

      <Card className="pb-0">
        <CardHeader>
          <CardTitle>Timeline</CardTitle>
          <CardDescription className="flex flex-wrap items-center gap-3">
            <Legend cls={BAR.ok} label="ok" />
            <Legend cls={BAR.denied} label="blocked / error" />
            <Legend cls={BAR.would_deny} label="would be blocked (observe, not blocked)" />
            <Legend cls={BAR.running} label="unfinished" />
          </CardDescription>
        </CardHeader>
        <div className="overflow-x-auto">
          <div className="min-w-[44rem]" role="list" aria-label="Spans">
            <div className="flex border-b px-3 py-1.5 text-[11px] uppercase tracking-wide text-muted-foreground">
              <div className="w-80 shrink-0">Span</div>
              <div className="relative flex-1">
                <span>0</span>
                <span className="absolute left-1/2 -translate-x-1/2">{formatMs(total / 2)}</span>
                <span className="absolute right-0">{formatMs(total)}</span>
              </div>
              <div className="w-20 shrink-0 text-right">Duration</div>
            </div>
            {tree.flat.map((s) => (
              <SpanRow
                key={s.spanId}
                span={s}
                startMs={tree.startMs}
                total={total}
                selected={s.spanId === selected}
                onSelect={() => setSelected(s.spanId === selected ? null : s.spanId)}
              />
            ))}
          </div>
        </div>
      </Card>

      {sel && <SpanDetail span={sel} href={href} />}
    </>
  );
}

function Legend({ cls, label }: { cls: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1">
      <span className={cx("inline-block h-2 w-4 rounded-sm", cls)} />
      {label}
    </span>
  );
}

function SpanRow({
  span,
  startMs,
  total,
  selected,
  onSelect,
}: {
  span: TraceSpan<EventRow>;
  startMs: number;
  total: number;
  selected: boolean;
  onSelect: () => void;
}) {
  const left = ((span.startMs - startMs) / total) * 100;
  const end = span.endMs ?? startMs + total;
  const width = Math.max(((end - span.startMs) / total) * 100, 0.4);
  const label = `${span.kind} ${span.name}, ${STATE_LABEL[span.state]}, ${span.durationMs !== null ? formatMs(span.durationMs) : "no duration"}`;
  return (
    <div role="listitem">
      <button
        type="button"
        onClick={onSelect}
        aria-pressed={selected}
        aria-label={label}
        className={cx("flex w-full items-center border-b px-3 py-1 text-left text-xs hover:bg-muted/60", selected && "bg-muted")}
      >
        <div className="flex w-80 shrink-0 items-center gap-1.5 overflow-hidden" style={{ paddingLeft: span.depth * 16 }}>
          <span className={cx(span.state === "denied" || span.state === "error" ? "text-critical-fg" : span.state === "would_deny" ? "text-warning-fg" : "text-muted-foreground")}>
            {KIND_ICON[span.kind]}
          </span>
          <span className="truncate font-mono" title={span.name}>
            {span.name}
          </span>
          {span.state !== "ok" && (
            <span
              className={cx(
                "shrink-0 rounded px-1 text-[10px] font-medium",
                span.state === "would_deny" ? "bg-warning-soft text-warning-fging-fg" : span.state === "running" ? "bg-muted text-muted-foreground-foreground" : "bg-danger-bg text-critical-fg",
              )}
            >
              {span.state === "would_deny" ? "WOULD_DENY" : span.state === "denied" ? "DENY" : span.state}
            </span>
          )}
          {span.missingParent && <span className="shrink-0 text-[10px] text-muted-foreground" title="Parent span outside this window">↑?</span>}
        </div>
        <div className="relative h-4 flex-1">
          <div
            className={cx("absolute top-0.5 h-3 rounded-sm", BAR[span.state], span.endMs === null && "opacity-60")}
            style={{ left: `${left}%`, width: `${Math.min(width, 100 - left)}%`, minWidth: 3 }}
          />
        </div>
        <div className="w-20 shrink-0 text-right tabular-nums text-muted-foreground">{span.durationMs !== null ? formatMs(span.durationMs) : "—"}</div>
      </button>
    </div>
  );
}

function SpanDetail({ span, href }: { span: TraceSpan<EventRow>; href: (p: string) => string }) {
  return (
    <Card className="mt-4">
      <CardHeader>
        <CardTitle>
          {span.kind}: <span className="font-mono">{span.name}</span>
        </CardTitle>
        <CardDescription>{STATE_LABEL[span.state]}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 px-0">
        <dl className="grid gap-x-4 gap-y-1.5 px-4 text-sm sm:grid-cols-[max-content_1fr]">
          <dt className="text-muted-foreground">span_id</dt>
          <dd className="break-all font-mono text-xs">{span.spanId.startsWith("event:") ? "— (event without span)" : span.spanId}</dd>
          <dt className="text-muted-foreground">parent_span_id</dt>
          <dd className="break-all font-mono text-xs">{span.parentSpanId ?? "— (root)"}</dd>
          <dt className="text-muted-foreground">agent_uid</dt>
          <dd className="break-all font-mono text-xs">{span.agentUid ?? "—"}</dd>
          {span.decision && (
            <>
              <dt className="text-muted-foreground">Policy</dt>
              <dd className="flex flex-wrap items-center gap-2">
                <DecisionBadge decision={span.decision} />
                {span.reasonCode && <code className="font-mono text-xs">{span.reasonCode}</code>}
              </dd>
            </>
          )}
        </dl>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="pl-4">When</TableHead>
              <TableHead>Event</TableHead>
              <TableHead>Policy</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Duration</TableHead>
              <TableHead className="text-right">Tokens in / out</TableHead>
              <TableHead className="pr-4">Error</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {span.events.map((e) => (
              <TableRow key={e.event_id}>
                <TableCell className="pl-4">
                  <Timestamp value={e.event_timestamp} seconds />
                </TableCell>
                <TableCell className="font-mono text-xs">{e.event_type}</TableCell>
                <TableCell>
                  {e.decision ? <DecisionBadge decision={e.decision} /> : "—"}
                  {e.reason_code && <div className="font-mono text-[11px] text-muted-foreground">{e.reason_code}</div>}
                </TableCell>
                <TableCell className="font-mono text-xs">{e.status ?? "—"}</TableCell>
                <TableCell className="text-right tabular-nums">{formatMs(e.duration_ms)}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {e.input_tokens?.toLocaleString() ?? "—"} / {e.output_tokens?.toLocaleString() ?? "—"}
                </TableCell>
                <TableCell className={cx("pr-4 font-mono text-xs", e.error_type && "text-critical-fg")}>{e.error_type ?? "—"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {span.agentUid && (
          <p className="px-4 text-xs text-muted-foreground">
            <Link className="underline underline-offset-4" href={href("/agents")}>
              View agents
            </Link>{" "}
            to check this agent&apos;s identity and rules.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
