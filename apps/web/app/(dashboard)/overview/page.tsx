"use client";

import { Activity, Clock, Inbox, Table2, TrendingDown, TrendingUp } from "lucide-react";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { Sparkline, TimeseriesChart } from "@/components/charts";
import { EmptyState, ErrorNotice, PageHeader, Timestamp } from "@/components/common";
import { AllClear, FindingSection, FyiAccordion, HealthBanner } from "@/components/insights";
import { StatusIcon } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type Finding, type FindingSeverity, type Onboarding, type Overview, type TimeseriesPoint, endpoints } from "@/lib/api";
import { formatMs, formatNumber, formatPercent } from "@/lib/format";
import { useApi, useInsights, useScope, useScopeQuery } from "@/lib/scope";
import { SEVERITY, toSeverity } from "@/lib/status";
import { cn } from "@/lib/utils";

export default function OverviewPage() {
  const { project, env, range } = useScope();
  const scopeQuery = useScopeQuery();
  const insights = useInsights();
  const [filter, setFilter] = useState<FindingSeverity | null>(null);

  const findings = insights.data?.findings ?? [];
  const show = (s: FindingSeverity) => !filter || filter === s;
  const bySev = (s: FindingSeverity) => findings.filter((f) => f.severity === s);
  const urgent = bySev("critical").length + bySev("warning").length;

  return (
    <>
      <PageHeader
        title="Overview"
        description={`What needs fixing, what needs a look, and how ${project.name} is doing (${env ? env.name : "all environments"}, last ${range}).`}
      />

      <div className="space-y-5">
        {insights.error && !insights.data ? (
          <ErrorNotice error={insights.error} title="Couldn't run health checks" onRetry={() => void insights.mutate()} />
        ) : !insights.data ? (
          <Skeleton className="h-28" />
        ) : (
          <>
            <HealthBanner insights={insights.data} filter={filter} onFilter={setFilter} />
            {show("critical") && (
              <FindingSection title="Needs fix" hint="Broken or unsafe right now" findings={bySev("critical")} scope={scopeQuery} />
            )}
            {show("warning") && (
              <FindingSection
                title="Needs attention"
                hint="Risky or misconfigured; review soon"
                findings={bySev("warning")}
                scope={scopeQuery}
              />
            )}
            {urgent === 0 && !filter && <AllClear checks={insights.data.checks} />}
            {show("info") && <FyiAccordion findings={bySev("info")} scope={scopeQuery} defaultOpen={filter === "info"} />}
          </>
        )}

        <Metrics findings={findings} />
      </div>
    </>
  );
}

// ------------------------------------------------------------------ metrics ---------
/** KPI → finding ids that may colour it. Tiles are only red/amber when such a finding exists. */
const TILE_FINDINGS: Record<string, string[]> = {
  errorRate: ["high_error_rate", "elevated_error_rate"],
  would: ["would_deny"],
  denials: ["repeated_denials", "policy_unreachable"],
};

function tileTone(id: string, findings: Finding[]): "critical" | "warning" | null {
  const hit = findings.filter((f) => TILE_FINDINGS[id]?.includes(f.id) && f.severity !== "info");
  if (!hit.length) return null;
  return hit.some((f) => f.severity === "critical") ? "critical" : "warning";
}

function pctChange(cur: number, prev: number | undefined): number | null {
  if (prev === undefined || prev === null) return null;
  if (prev === 0) return cur === 0 ? 0 : null;
  return (cur - prev) / prev;
}

function Metrics({ findings }: { findings: Finding[] }) {
  const { project, envId, range, href } = useScope();
  const q = { range, environment_id: envId };
  const overview = useApi<Overview>(endpoints.analytics(project.id, "overview", q), { refreshInterval: 60_000 });
  const onboarding = useApi<Onboarding>(endpoints.onboarding(project.id));
  const w = overview.data?.window;
  const prevQuery =
    w && Date.parse(w.to) > Date.parse(w.from)
      ? {
          range,
          environment_id: envId,
          from: new Date(2 * Date.parse(w.from) - Date.parse(w.to)).toISOString(),
          to: w.from,
        }
      : null;
  // Previous period for trend arrows; silently absent if it exceeds the lookback limit.
  const prev = useApi<Overview>(prevQuery ? endpoints.analytics(project.id, "overview", prevQuery) : null);

  if (overview.error) return <ErrorNotice error={overview.error} title="Couldn't load metrics" onRetry={() => void overview.mutate()} />;
  if (!overview.data) {
    return (
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {Array.from({ length: 8 }, (_, i) => (
          <Skeleton key={i} className="h-24" />
        ))}
      </div>
    );
  }

  const { totals, latency, timeseries, bucket } = overview.data;
  const p = prev.data?.totals;
  const neverConnected = onboarding.data && !onboarding.data.last_event_at;

  if (totals.events === 0) {
    return (
      <Card>
        <EmptyState
          icon={<Inbox className="size-8" aria-hidden />}
          title={neverConnected ? "No agent activity yet" : "No activity in this time window"}
          action={
            neverConnected ? (
              <Button asChild>
                <Link href={`/onboarding?project=${project.id}`}>Connect an agent</Link>
              </Button>
            ) : undefined
          }
        >
          {neverConnected
            ? "Create an SDK key, add AgentControlPlugin to your ADK app and run it once. Metrics show up within a minute or two."
            : `Nothing was recorded in the last ${range}. Pick a longer range in the top bar.`}
        </EmptyState>
      </Card>
    );
  }

  const spark = (k: keyof Omit<TimeseriesPoint, "bucket">) => timeseries.map((t) => Number(t[k]) || 0);
  const tokens = totals.input_tokens + totals.output_tokens;
  const prevLabel = `vs previous ${range}`;

  return (
    <section aria-label="Metrics" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold">Activity</h2>
        <p className="text-xs text-muted-foreground">
          <Clock className="mr-1 inline size-3.5 align-[-2px]" aria-hidden />
          Last event <Timestamp value={totals.last_event_at} relative /> · analytics can lag ingestion by a few minutes
        </p>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Runs" value={formatNumber(totals.runs)} sub={`${formatNumber(totals.failed_runs)} failed`} trend={pctChange(totals.runs, p?.runs)} trendLabel={prevLabel} spark={spark("runs")} />
        <Kpi label="Active agents" value={formatNumber(totals.active_agents)} sub="reporting via SDK" trend={pctChange(totals.active_agents, p?.active_agents)} trendLabel={prevLabel} href={href("/agents")} />
        <Kpi label="Tool calls" value={formatNumber(totals.tool_calls)} sub={`${formatNumber(totals.tool_allowed)} approved by policy`} trend={pctChange(totals.tool_calls, p?.tool_calls)} trendLabel={prevLabel} spark={spark("tool_calls")} />
        <Kpi
          label="Blocked actions"
          value={formatNumber(totals.denials)}
          sub="stopped by policy"
          tone={tileTone("denials", findings)}
          trend={pctChange(totals.denials, p?.denials)}
          trendLabel={prevLabel}
          spark={spark("denials")}
          href={href("/security", { decision: "DENY" })}
        />
        <Kpi
          label="Would be blocked"
          value={formatNumber(totals.would_denials)}
          sub="allowed: observe mode"
          tone={tileTone("would", findings)}
          trend={pctChange(totals.would_denials, p?.would_denials)}
          trendLabel={prevLabel}
          spark={spark("would_denials")}
          href={href("/security", { decision: "WOULD_DENY" })}
        />
        <Kpi
          label="Failed runs"
          value={formatPercent(totals.error_rate)}
          sub={`${formatNumber(totals.failed_runs)} of ${formatNumber(totals.runs)} runs`}
          tone={tileTone("errorRate", findings)}
          trend={p ? pctChange(totals.error_rate, p.error_rate) : null}
          trendLabel={prevLabel}
          spark={spark("errors")}
          href={href("/traces", { status: "error" })}
        />
        <Kpi label="Model calls" value={formatNumber(totals.model_calls)} trend={pctChange(totals.model_calls, p?.model_calls)} trendLabel={prevLabel} spark={spark("model_calls")} />
        {totals.token_usage_available ? (
          <Kpi
            label="Tokens"
            value={formatNumber(tokens)}
            sub={`${formatNumber(totals.input_tokens)} in · ${formatNumber(totals.output_tokens)} out`}
            trend={p ? pctChange(tokens, p.input_tokens + p.output_tokens) : null}
            trendLabel={prevLabel}
          />
        ) : (
          <Kpi label="Tokens" value="—" sub="Model usage unavailable" />
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <ChartCard
          className="lg:col-span-2"
          title="Over time"
          description={`Per ${bucket}, local time`}
          data={timeseries}
          bucket={bucket}
        />
        <Card size="sm">
          <CardHeader>
            <CardTitle>Response times</CardTitle>
            <CardDescription>Median and slowest 5%, measured by the SDK</CardDescription>
          </CardHeader>
          <CardContent className="px-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-4">Step</TableHead>
                  <TableHead className="text-right">Median</TableHead>
                  <TableHead className="text-right">p95</TableHead>
                  <TableHead className="pr-4 text-right">Count</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(
                  [
                    ["run", "Whole run"],
                    ["agent", "Agent turn"],
                    ["model", "Model call"],
                    ["tool", "Tool call"],
                  ] as const
                ).map(([k, label]) => (
                  <TableRow key={k}>
                    <TableCell className="pl-4">{label}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatMs(latency[k]?.p50_ms)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatMs(latency[k]?.p95_ms)}</TableCell>
                    <TableCell className="pr-4 text-right tabular-nums">{formatNumber(latency[k]?.count ?? 0)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>
    </section>
  );
}

function Kpi({
  label,
  value,
  sub,
  tone,
  trend,
  trendLabel,
  spark,
  href,
}: {
  label: string;
  value: string;
  sub?: ReactNode;
  tone?: "critical" | "warning" | null;
  trend?: number | null;
  trendLabel?: string;
  spark?: number[];
  href?: string;
}) {
  const t = tone ? toSeverity(tone) : null;
  const body = (
    <>
      <div className="flex items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
          {t && <StatusIcon status={t} className="size-3.5" />}
          {label}
          {t && <span className="sr-only">({SEVERITY[t].label})</span>}
        </p>
        {spark && <Sparkline values={spark} className={cn("shrink-0", t ? SEVERITY[t].solid : "text-muted-foreground/70")} />}
      </div>
      <div className="mt-1 flex items-baseline gap-2">
        <p className={cn("text-2xl font-semibold tabular-nums", t && SEVERITY[t].text)}>{value}</p>
        {trend === 0 && <span className="text-xs text-muted-foreground">no change</span>}
        {trend !== null && trend !== undefined && trend !== 0 && Number.isFinite(trend) && (
          <span className="inline-flex items-center gap-0.5 text-xs text-muted-foreground" title={trendLabel}>
            {trend >= 0 ? <TrendingUp className="size-3" aria-hidden /> : <TrendingDown className="size-3" aria-hidden />}
            {trend >= 0 ? "+" : ""}
            {Math.round(trend * 100)}%<span className="sr-only"> {trendLabel}</span>
          </span>
        )}
      </div>
      {sub && <p className="mt-0.5 truncate text-xs text-muted-foreground">{sub}</p>}
    </>
  );
  const cls = cn("block rounded-xl bg-card p-3.5 ring-1 ring-foreground/10 transition-colors", t && cn(SEVERITY[t].tint, t === "critical" ? "ring-critical-line" : "ring-warning-line"));
  return href ? (
    <Link href={href} className={cn(cls, "hover:bg-muted/60 focus-visible:ring-2")}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

function ChartCard({
  title,
  description,
  data,
  bucket,
  className,
}: {
  title: string;
  description: string;
  data: TimeseriesPoint[];
  bucket: "hour" | "day";
  className?: string;
}) {
  const [view, setView] = useState<"activity" | "outcomes" | "table">("activity");
  const series =
    view === "outcomes"
      ? ([
          { key: "denials", label: "Blocked", color: "denied" },
          { key: "would_denials", label: "Would be blocked", color: "would" },
          { key: "errors", label: "Errors", color: "error" },
        ] as const)
      : ([
          { key: "runs", label: "Runs", color: "s1" },
          { key: "tool_calls", label: "Tool calls", color: "s2" },
          { key: "model_calls", label: "Model calls", color: "s3" },
        ] as const);
  return (
    <Card size="sm" className={className}>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
        <CardAction className="flex gap-1" role="group" aria-label="Chart view">
          {(
            [
              ["activity", "Activity", Activity],
              ["outcomes", "Problems", Activity],
              ["table", "Table", Table2],
            ] as const
          ).map(([v, label, Icon]) => (
            <Button key={v} size="xs" variant={view === v ? "secondary" : "ghost"} aria-pressed={view === v} onClick={() => setView(v)}>
              {v === "table" && <Icon aria-hidden />}
              {label}
            </Button>
          ))}
        </CardAction>
      </CardHeader>
      <CardContent>
        {view === "table" ? (
          <div className="max-h-52 overflow-y-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Time</TableHead>
                  <TableHead className="text-right">Runs</TableHead>
                  <TableHead className="text-right">Tool calls</TableHead>
                  <TableHead className="text-right">Blocked</TableHead>
                  <TableHead className="text-right">Would block</TableHead>
                  <TableHead className="text-right">Errors</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.map((p) => (
                  <TableRow key={p.bucket}>
                    <TableCell>
                      <Timestamp value={p.bucket} />
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{formatNumber(p.runs)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatNumber(p.tool_calls)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatNumber(p.denials)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatNumber(p.would_denials)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatNumber(p.errors)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : (
          <TimeseriesChart title={title} data={data} bucket={bucket} series={[...series]} height={210} />
        )}
      </CardContent>
    </Card>
  );
}
