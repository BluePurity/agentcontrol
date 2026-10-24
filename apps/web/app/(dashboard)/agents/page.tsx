"use client";

import { Bot, CornerDownRight, Share2 } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { AgentStatusBadge, IdentityBadges } from "@/components/agent-badges";
import { EmptyState, ErrorNotice, PageHeader, TableSkeleton, Timestamp } from "@/components/common";
import { StatusDot } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type AgentAnalytics, type AgentAnalyticsRow, type AgentList, type AgentListItem, endpoints } from "@/lib/api";
import { type AgentNode, buildAgentTree } from "@/lib/agent-tree";
import { formatMs, formatNumber } from "@/lib/format";
import { useApi, useScope } from "@/lib/scope";
import { sortWorstFirst } from "@/lib/status";
import { cn } from "@/lib/utils";

interface Health {
  status: string; // critical | warning | healthy | none
  reason: string;
}

interface MergedRow {
  key: string;
  agent: AgentListItem | null;
  stats: AgentAnalyticsRow | null;
  health: Health;
}

function healthOf(agent: AgentListItem | null, stats: AgentAnalyticsRow | null): Health {
  if (stats?.health) return stats.health;
  if (agent?.status === "blocked") return { status: "warning", reason: "Blocked by admin" };
  return { status: "none", reason: "No activity in the selected window" };
}

const isIssue = (h: Health) => h.status === "critical" || h.status === "warning";

export default function AgentsPage() {
  const { project, envId, range, href } = useScope();
  const list = useApi<AgentList>(endpoints.agents(project.id, envId));
  const stats = useApi<AgentAnalytics>(endpoints.analytics(project.id, "agents", { range, environment_id: envId }));
  const [onlyIssues, setOnlyIssues] = useState(false);

  const rows = useMemo<MergedRow[]>(() => {
    if (!list.data) return [];
    const byUid = new Map((stats.data?.agents ?? []).map((r) => [r.agent_uid, r]));
    const out: MergedRow[] = list.data.agents.map((a) => {
      const s = byUid.get(a.agent_uid) ?? null;
      return { key: a.id, agent: a, stats: s, health: healthOf(a, s) };
    });
    const known = new Set(list.data.agents.map((a) => a.agent_uid));
    for (const r of stats.data?.agents ?? []) {
      if (!known.has(r.agent_uid)) out.push({ key: `uid:${r.agent_uid}`, agent: null, stats: r, health: healthOf(null, r) });
    }
    // "none" (no activity) sorts after healthy.
    return sortWorstFirst(out, (r) => (r.health.status === "none" ? undefined : r.health.status)).sort(
      (a, b) => Number(a.health.status === "none") - Number(b.health.status === "none"),
    );
  }, [list.data, stats.data]);

  const healthById = useMemo(() => new Map(rows.filter((r) => r.agent).map((r) => [r.agent!.id, r.health])), [rows]);
  const tree = useMemo(() => (list.data ? buildAgentTree(list.data.agents, list.data.relationships) : []), [list.data]);
  const issues = rows.filter((r) => isIssue(r.health)).length;
  const visible = onlyIssues ? rows.filter((r) => isIssue(r.health)) : rows;

  const header = (
    <PageHeader
      title="Agents"
      description="Every agent the SDK has seen, how they're connected, and which ones are having trouble."
      actions={<IdentityBadges />}
    />
  );

  if (list.error) {
    return (
      <>
        {header}
        <ErrorNotice error={list.error} title="Couldn't load agents" onRetry={() => void list.mutate()} />
      </>
    );
  }

  if (list.data && list.data.agents.length === 0 && !stats.data?.agents.length) {
    return (
      <>
        {header}
        <Card>
          <EmptyState
            icon={<Bot className="size-8" aria-hidden />}
            title="No agents yet"
            action={
              <Button asChild>
                <Link href={`/onboarding?project=${project.id}`}>Connect an agent</Link>
              </Button>
            }
          >
            Agents appear after your app runs once with AgentControlPlugin installed.
          </EmptyState>
        </Card>
      </>
    );
  }

  return (
    <>
      {header}
      <div className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle>All agents</CardTitle>
            <CardDescription>
              {issues > 0 ? `${issues} of ${rows.length} need a look. ` : `All ${rows.length} look fine. `}
              Worst first · activity in the last {range}
            </CardDescription>
            <CardAction className="flex items-center gap-2">
              <Switch id="agents-only-issues" checked={onlyIssues} onCheckedChange={setOnlyIssues} />
              <Label htmlFor="agents-only-issues">Show only issues</Label>
            </CardAction>
          </CardHeader>
          <CardContent className="px-0">
            {!list.data ? (
              <TableSkeleton />
            ) : visible.length === 0 ? (
              <p className="px-4 py-6 text-sm text-muted-foreground">No agents with issues. Turn off the filter to see all.</p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-4">Health</TableHead>
                    <TableHead>Agent</TableHead>
                    <TableHead>Framework / model</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Runs</TableHead>
                    <TableHead className="text-right">Tool calls</TableHead>
                    <TableHead className="text-right">Blocked</TableHead>
                    <TableHead className="text-right">Errors</TableHead>
                    <TableHead className="text-right">p95</TableHead>
                    <TableHead className="pr-4">Last seen</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {visible.map(({ key, agent, stats: s, health }) => (
                    <TableRow key={key} className={cn(health.status === "critical" && "bg-critical-soft/40")}>
                      <TableCell className="pl-4">
                        <StatusDot status={health.status} reason={health.reason} />
                      </TableCell>
                      <TableCell>
                        {agent ? (
                          <Link className="font-medium underline-offset-4 hover:underline" href={href(`/agents/${agent.id}`)}>
                            {agent.display_name || agent.agent_path}
                          </Link>
                        ) : (
                          <span className="font-medium">{s?.display_name || s?.agent_path || s?.agent_uid}</span>
                        )}
                        <div className="font-mono text-[11px] text-muted-foreground">{agent?.agent_path ?? s?.agent_uid}</div>
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {agent?.framework ?? "—"}
                        {agent?.model && <div>{agent.model}</div>}
                      </TableCell>
                      <TableCell>
                        <AgentStatusBadge status={agent?.status ?? s?.status ?? "unregistered"} />
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{formatNumber(s?.runs ?? 0)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatNumber(s?.tool_calls ?? 0)}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {formatNumber(s?.denials ?? 0)}
                        {(s?.would_denials ?? 0) > 0 && (
                          <span className="block text-[11px] text-warning-fg">+{formatNumber(s?.would_denials)} would be</span>
                        )}
                      </TableCell>
                      <TableCell className={cn("text-right tabular-nums", (s?.errors ?? 0) > 0 && "text-critical-fg")}>
                        {formatNumber(s?.errors ?? 0)}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{formatMs(s?.p95_duration_ms)}</TableCell>
                      <TableCell className="pr-4">
                        <Timestamp value={agent?.last_seen_at ?? s?.last_event_at} relative />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
            {stats.error && (
              <div className="px-4 pt-3">
                <ErrorNotice error={stats.error} title="Activity numbers unavailable" />
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>How agents are connected</CardTitle>
            <CardDescription className="flex flex-wrap items-center gap-3">
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block h-0 w-5 border-t-2 border-solid border-foreground/50" /> configured sub-agent
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block h-0 w-5 border-t-2 border-dashed border-info" /> observed handoff
              </span>
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!list.data ? (
              <TableSkeleton rows={3} />
            ) : (
              <ul role="tree" aria-label="Agent hierarchy" className="space-y-1 text-sm">
                {tree.map((n) => (
                  <TreeNode key={n.agent.id} node={n} href={href} health={healthById} />
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

function TreeNode({
  node,
  href,
  health,
}: {
  node: AgentNode<AgentListItem>;
  href: (p: string) => string;
  health: Map<string, Health>;
}) {
  const a = node.agent;
  const h = health.get(a.id) ?? { status: "none", reason: "No activity" };
  return (
    <li role="treeitem" aria-expanded={node.children.length ? true : undefined} aria-selected={false}>
      <div className="flex flex-wrap items-center gap-2 py-0.5">
        <StatusDot status={h.status} reason={h.reason} showLabel={false} />
        <Link href={href(`/agents/${a.id}`)} className="font-medium underline-offset-4 hover:underline">
          {a.display_name || a.agent_path}
        </Link>
        {a.status === "blocked" && <AgentStatusBadge status="blocked" />}
        {a.agent_type && <span className="text-xs text-muted-foreground">{a.agent_type}</span>}
      </div>
      {(node.children.length > 0 || node.handoffs.length > 0) && (
        <ul role="group" className="ml-1.5 space-y-1 border-l-2 border-solid border-foreground/20 pl-4">
          {node.children.map((c) => (
            <TreeNode key={c.agent.id} node={c} href={href} health={health} />
          ))}
          {node.handoffs.map((x) => (
            <li
              key={`h-${x.id}`}
              role="treeitem"
              aria-selected={false}
              className="-ml-4 flex flex-wrap items-center gap-2 border-l-2 border-dashed border-info py-0.5 pl-4 text-muted-foreground"
            >
              <CornerDownRight className="size-3.5" aria-hidden />
              <Share2 className="size-3.5 text-info" aria-hidden />
              <span className="text-xs text-info-fg">observed handoff →</span>
              <Link href={href(`/agents/${x.id}`)} className="underline-offset-4 hover:underline">
                {x.display_name || x.agent_path}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}
