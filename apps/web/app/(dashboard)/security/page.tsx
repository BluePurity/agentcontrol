"use client";

import { ShieldAlert } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import useSWRInfinite from "swr/infinite";
import { DecisionBadge } from "@/components/agent-badges";
import { EmptyState, ErrorNotice, PageHeader, TableSkeleton, Timestamp } from "@/components/common";
import { EventsTable } from "@/components/events-table";
import { SimpleSelect } from "@/components/simple-select";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  type ApiError,
  type AuditEntry,
  type DecisionPage,
  type EventPage,
  type SecurityEvent,
  endpoints,
  swrFetcher,
} from "@/lib/api";
import { formatNumber, shortId } from "@/lib/format";
import { useApi, useInsights, useScope } from "@/lib/scope";
import { cn } from "@/lib/utils";

type DecisionFilter = "" | "DENY" | "WOULD_DENY";
const TABS = ["blocked", "telemetry", "alerts", "history"] as const;
type Tab = (typeof TABS)[number];

function useUrlState() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("decision");
  const decision: DecisionFilter = raw === "DENY" || raw === "WOULD_DENY" ? raw : "";
  const tabParam = params.get("tab");
  const set = (patch: Record<string, string | null>) => {
    const q = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(patch)) {
      if (v) q.set(k, v);
      else q.delete(k);
    }
    router.replace(`${pathname}?${q.toString()}`);
  };
  return { decision, tabParam: TABS.includes(tabParam as Tab) ? (tabParam as Tab) : null, set };
}

export default function SecurityPage() {
  const { decision, tabParam, set } = useUrlState();
  const insights = useInsights();
  const securityFindings = (insights.data?.findings ?? []).filter((f) => f.id === "key_misuse" || f.id === "unknown_agent");
  // Land on alerts when that's where the problem is and the link didn't ask for a decision filter.
  const tab: Tab = tabParam ?? (decision ? "blocked" : securityFindings.length ? "alerts" : "blocked");

  return (
    <>
      <PageHeader
        title="Security"
        description="Actions your policies stopped (or would stop), suspicious key use, unknown agents, and who changed what."
      />
      <Tabs value={tab} onValueChange={(v) => set({ tab: v })}>
        <TabsList className="mb-3 flex-wrap">
          <TabsTrigger value="blocked">Blocked actions</TabsTrigger>
          <TabsTrigger value="telemetry">Blocked tool calls</TabsTrigger>
          <TabsTrigger value="alerts">
            Key &amp; identity alerts
            {securityFindings.length > 0 && <StatusBadge status={securityFindings.some((f) => f.severity === "critical") ? "critical" : "warning"} label={String(securityFindings.length)} />}
          </TabsTrigger>
          <TabsTrigger value="history">Change history</TabsTrigger>
        </TabsList>
        <TabsContent value="blocked">
          <DecisionLog decision={decision} onDecision={(d) => set({ decision: d || null })} />
        </TabsContent>
        <TabsContent value="telemetry">
          <DeniedEvents decision={decision} onDecision={(d) => set({ decision: d || null })} />
        </TabsContent>
        <TabsContent value="alerts">
          <SecurityEvents />
        </TabsContent>
        <TabsContent value="history">
          <AuditLog />
        </TabsContent>
      </Tabs>
    </>
  );
}

function DecisionFilterSelect({ value, onChange }: { value: DecisionFilter; onChange: (v: DecisionFilter) => void }) {
  return (
    <SimpleSelect
      aria-label="Filter by outcome"
      value={value}
      onChange={(v) => onChange(v as DecisionFilter)}
      emptyLabel="All outcomes"
      options={[
        { value: "DENY", label: "Blocked" },
        { value: "WOULD_DENY", label: "Would be blocked (observe)" },
      ]}
    />
  );
}

function DecisionLog({ decision, onDecision }: { decision: DecisionFilter; onDecision: (d: DecisionFilter) => void }) {
  const { project, envId, href } = useScope();
  const pages = useSWRInfinite<DecisionPage, ApiError>(
    (i, prev: DecisionPage | null) => {
      if (prev && !prev.next_before) return null;
      return endpoints.decisions(project.id, { decision: "DENY", environment_id: envId, before: i === 0 ? null : prev?.next_before, limit: 100 });
    },
    swrFetcher,
    { revalidateFirstPage: false, revalidateOnFocus: false },
  );
  const all = pages.data?.flatMap((p) => p.items) ?? [];
  // The API stores observe-mode denials as DENY with enforced=false; split them here.
  const items = all.filter((d) => (decision === "DENY" ? d.enforced : decision === "WOULD_DENY" ? !d.enforced : true));
  const hasMore = !!pages.data?.[pages.data.length - 1]?.next_before;
  const envName = (id: string) => project.environments.find((e) => e.id === id)?.name ?? shortId(id);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Blocked actions</CardTitle>
        <CardDescription>
          Protected tool calls a policy refused. Amber rows ran anyway because the environment is in observe mode.
        </CardDescription>
        <CardAction>
          <DecisionFilterSelect value={decision} onChange={onDecision} />
        </CardAction>
      </CardHeader>
      <CardContent className="px-0">
        {pages.error ? (
          <div className="px-4">
            <ErrorNotice error={pages.error} title="Couldn't load decisions" onRetry={() => void pages.mutate()} />
          </div>
        ) : !pages.data ? (
          <TableSkeleton />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<ShieldAlert className="size-8" aria-hidden />}
            title={decision ? "Nothing matches this filter" : "Nothing has been blocked"}
            action={
              decision ? (
                <Button variant="outline" onClick={() => onDecision("")}>
                  Show all outcomes
                </Button>
              ) : undefined
            }
          >
            {decision ? `Loaded ${formatNumber(all.length)} recent denials; none ${decision === "DENY" ? "were enforced" : "were observe-only"}.` : "Refused protected tool calls show up here with the rule version and reason."}
          </EmptyState>
        ) : (
          <>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-4">When</TableHead>
                  <TableHead>Agent</TableHead>
                  <TableHead>Action / tool</TableHead>
                  <TableHead>Outcome</TableHead>
                  <TableHead>Reason</TableHead>
                  <TableHead className="text-right">Policy v</TableHead>
                  <TableHead>Environment</TableHead>
                  <TableHead className="pr-4">Request / trace</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.map((d) => (
                  <TableRow key={d.id} className={cn(d.enforced ? "bg-critical-soft/40" : "bg-warning-soft/60")}>
                    <TableCell className="pl-4">
                      <Timestamp value={d.created_at} relative />
                    </TableCell>
                    <TableCell>
                      {d.agent_id ? (
                        <Link className="underline-offset-4 hover:underline" href={href(`/agents/${d.agent_id}`)}>
                          {d.agent_path ?? shortId(d.agent_uid)}
                        </Link>
                      ) : (
                        <span className="font-mono text-xs">{d.agent_path ?? d.agent_uid ?? "unknown"}</span>
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-xs">
                      {d.action ?? "—"}
                      {d.tool_key && <div className="text-muted-foreground">{d.tool_key}</div>}
                    </TableCell>
                    <TableCell>
                      <DecisionBadge decision={d.decision} enforced={d.enforced} />
                    </TableCell>
                    <TableCell className="font-mono text-xs">{d.reason_code ?? "—"}</TableCell>
                    <TableCell className="text-right tabular-nums">{d.policy_version ?? "—"}</TableCell>
                    <TableCell>
                      {envName(d.environment_id)} <span className="text-xs text-muted-foreground">({d.mode})</span>
                    </TableCell>
                    <TableCell className="pr-4 font-mono text-xs">
                      <span title={d.request_id}>{shortId(d.request_id)}</span>
                      {d.trace_id && (
                        <div>
                          <Link className="underline-offset-4 hover:underline" href={href(`/traces/${d.trace_id}`)}>
                            trace {shortId(d.trace_id)}
                          </Link>
                        </div>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {hasMore && (
              <div className="border-t p-3 text-center">
                <Button size="sm" variant="outline" disabled={pages.isValidating} onClick={() => void pages.setSize(pages.size + 1)}>
                  {pages.isValidating ? "Loading…" : "Load older"}
                </Button>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

function DeniedEvents({ decision, onDecision }: { decision: DecisionFilter; onDecision: (d: DecisionFilter) => void }) {
  const { project, envId, range } = useScope();
  const pages = useSWRInfinite<EventPage, ApiError>(
    (i, prev: EventPage | null) => {
      if (prev && !prev.next_cursor) return null;
      return endpoints.analytics(project.id, "events", {
        range,
        environment_id: envId,
        event_type: "tool_denied",
        decision: decision || null,
        limit: 50,
        cursor: i === 0 ? null : prev?.next_cursor,
      });
    },
    swrFetcher,
    { revalidateFirstPage: false, revalidateOnFocus: false },
  );
  const items = pages.data?.flatMap((p) => p.items) ?? [];
  const hasMore = !!pages.data?.[pages.data.length - 1]?.next_cursor;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Blocked tool calls</CardTitle>
        <CardDescription>What the SDK reported in the last {range}, including calls in observe mode that were not actually blocked.</CardDescription>
        <CardAction>
          <DecisionFilterSelect value={decision} onChange={onDecision} />
        </CardAction>
      </CardHeader>
      <CardContent className="px-0">
        {pages.error ? (
          <div className="px-4">
            <ErrorNotice error={pages.error} onRetry={() => void pages.mutate()} />
          </div>
        ) : !pages.data ? (
          <TableSkeleton />
        ) : (
          <>
            <EventsTable items={items} showAgent empty="No blocked tool calls in this window." />
            {hasMore && (
              <div className="border-t p-3 text-center">
                <Button size="sm" variant="outline" disabled={pages.isValidating} onClick={() => void pages.setSize(pages.size + 1)}>
                  {pages.isValidating ? "Loading…" : "Load older"}
                </Button>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

const KIND_LABEL: Record<string, { label: string; status: "critical" | "warning" | "info" }> = {
  revoked_key_used: { label: "Revoked key used", status: "critical" },
  expired_key_used: { label: "Expired key used", status: "critical" },
  invalid_key_secret: { label: "Wrong key secret", status: "critical" },
  invalid_key: { label: "Unknown key", status: "critical" },
  scope_denied: { label: "Key lacks permission", status: "warning" },
  unknown_agent: { label: "Unknown agent", status: "warning" },
};

function SecurityEvents() {
  const { project, href } = useScope();
  const ev = useApi<SecurityEvent[]>(endpoints.securityEvents(project.id));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Key &amp; identity alerts</CardTitle>
        <CardDescription>Requests with revoked, expired or wrong SDK keys, and agents that were never registered. Only key prefixes are stored.</CardDescription>
        <CardAction>
          <Button asChild variant="outline" size="sm">
            <Link href={href("/settings") + "#keys"}>Manage keys</Link>
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="px-0">
        {ev.error ? (
          <div className="px-4">
            <ErrorNotice error={ev.error} onRetry={() => void ev.mutate()} />
          </div>
        ) : !ev.data ? (
          <TableSkeleton />
        ) : ev.data.length === 0 ? (
          <EmptyState title="No alerts">Bad key use and unknown agents will be listed here.</EmptyState>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">When</TableHead>
                <TableHead>What</TableHead>
                <TableHead>Key prefix</TableHead>
                <TableHead className="pr-4">Details</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {ev.data.map((e) => {
                const k = KIND_LABEL[e.kind] ?? { label: e.kind, status: "info" as const };
                return (
                  <TableRow key={e.id}>
                    <TableCell className="pl-4">
                      <Timestamp value={e.created_at} relative />
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={k.status} label={k.label} />
                    </TableCell>
                    <TableCell className="font-mono text-xs">{e.key_prefix ?? "—"}</TableCell>
                    <TableCell className="max-w-md whitespace-normal break-all pr-4 font-mono text-xs">
                      <Details value={e.details} />
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function AuditLog() {
  const { project } = useScope();
  const log = useApi<AuditEntry[]>(endpoints.auditLog(project.id));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Change history</CardTitle>
        <CardDescription>Configuration changes in this project (latest 100).</CardDescription>
      </CardHeader>
      <CardContent className="px-0">
        {log.error ? (
          <div className="px-4">
            <ErrorNotice error={log.error} onRetry={() => void log.mutate()} />
          </div>
        ) : !log.data ? (
          <TableSkeleton />
        ) : log.data.length === 0 ? (
          <EmptyState title="No changes yet" />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">When</TableHead>
                <TableHead>Who</TableHead>
                <TableHead>Change</TableHead>
                <TableHead>Target</TableHead>
                <TableHead className="pr-4">Details</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {log.data.map((a) => (
                <TableRow key={a.id}>
                  <TableCell className="pl-4">
                    <Timestamp value={a.created_at} relative />
                  </TableCell>
                  <TableCell>{a.actor ?? <span className="text-muted-foreground">system</span>}</TableCell>
                  <TableCell className="font-mono text-xs">{a.action}</TableCell>
                  <TableCell className="font-mono text-xs">
                    {a.target_type ?? "—"} <span className="text-muted-foreground">{shortId(a.target_id)}</span>
                  </TableCell>
                  <TableCell className="max-w-md whitespace-normal break-all pr-4 font-mono text-xs">
                    <Details value={a.details} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function Details({ value }: { value: Record<string, unknown> | null }) {
  if (!value || Object.keys(value).length === 0) return <span className="text-muted-foreground">—</span>;
  return (
    <span>
      {Object.entries(value).map(([k, v]) => (
        <span key={k} className="mr-2 inline-block">
          <span className="text-muted-foreground">{k}=</span>
          {typeof v === "object" ? JSON.stringify(v) : String(v)}
        </span>
      ))}
    </span>
  );
}
