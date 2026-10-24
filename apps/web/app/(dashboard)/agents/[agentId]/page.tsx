"use client";

import { ArrowLeft, Ban, CheckCircle2, Lock } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { type ReactNode, useState } from "react";
import { AgentStatusBadge, DecisionBadge, IdentityBadges, RelationBadge } from "@/components/agent-badges";
import { ErrorNotice, PageHeader, ReadOnlyHint, TableSkeleton, Timestamp } from "@/components/common";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { EventsTable } from "@/components/events-table";
import { StatusBadge, StatusDot } from "@/components/status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type AgentAnalytics, type AgentDetail, type EventPage, type RelatedAgent, api, endpoints, paths } from "@/lib/api";
import { formatMs, formatNumber, shortId } from "@/lib/format";
import { useApi, useScope } from "@/lib/scope";
import { cn } from "@/lib/utils";

export default function AgentDetailPage() {
  const { agentId } = useParams<{ agentId: string }>();
  const { project, envId, range, href, canEdit } = useScope();
  const detail = useApi<AgentDetail>(endpoints.agent(project.id, agentId));
  const uid = detail.data?.agent.agent_uid;
  const stats = useApi<AgentAnalytics>(endpoints.analytics(project.id, "agents", { range, environment_id: envId }));
  const events = useApi<EventPage>(
    uid ? endpoints.analytics(project.id, "events", { range, environment_id: envId, agent_uid: uid, limit: 50 }) : null,
  );
  const [confirm, setConfirm] = useState(false);

  const back = (
    <Link href={href("/agents")} className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
      <ArrowLeft className="size-4" aria-hidden /> Agents
    </Link>
  );

  if (detail.error) {
    return (
      <>
        {back}
        <ErrorNotice error={detail.error} title="Couldn't load this agent" onRetry={() => void detail.mutate()} />
      </>
    );
  }
  if (!detail.data) {
    return (
      <>
        {back}
        <Skeleton className="mb-4 h-10 w-1/2" />
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-56" />
          <Skeleton className="h-56" />
        </div>
      </>
    );
  }

  const { agent, parents, children, tools, policies, recent_decisions } = detail.data;
  const s = stats.data?.agents.find((r) => r.agent_uid === agent.agent_uid);
  const blocked = agent.status === "blocked";
  const envName = (id: string | null) => (id ? (project.environments.find((e) => e.id === id)?.name ?? shortId(id)) : "all");

  return (
    <>
      {back}
      <PageHeader
        title={
          <span className="inline-flex flex-wrap items-center gap-2">
            {agent.display_name || agent.agent_path}
            <AgentStatusBadge status={agent.status} />
            {s?.health && <StatusDot status={s.health.status} reason={s.health.reason} />}
          </span>
        }
        description="Identity, permissions and recent activity for this agent."
        actions={
          canEdit ? (
            <Button variant={blocked ? "outline" : "destructive"} onClick={() => setConfirm(true)}>
              {blocked ? <CheckCircle2 /> : <Ban />}
              {blocked ? "Unblock agent" : "Block agent"}
            </Button>
          ) : (
            <ReadOnlyHint>View only: blocking needs admin or owner.</ReadOnlyHint>
          )
        }
      />
      <div className="-mt-3 mb-5 flex flex-wrap gap-1.5">
        <IdentityBadges />
      </div>

      <ConfirmDialog
        open={confirm}
        onClose={() => setConfirm(false)}
        title={blocked ? "Unblock this agent?" : "Block this agent?"}
        confirmLabel={blocked ? "Unblock" : "Block agent"}
        danger={!blocked}
        successMessage={blocked ? "Agent unblocked" : "Agent blocked"}
        onConfirm={async () => {
          await api.patch(paths.agent(project.id, agent.id), { status: blocked ? "observed" : "blocked" });
          await detail.mutate();
        }}
      >
        {blocked ? (
          <p>Protected tool calls from this agent will be checked against your policies again.</p>
        ) : (
          <p>
            Every protected tool call from <strong>{agent.agent_path}</strong> will be blocked in environments that enforce policies.
            Environments in observe mode only record &ldquo;would block&rdquo;. This change is audited.
          </p>
        )}
      </ConfirmDialog>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Identity</CardTitle>
            <CardDescription>Reported by the SDK installation. Not cryptographically verified.</CardDescription>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1.5 text-sm">
              <Meta label="agent_uid">
                <code className="break-all font-mono text-xs">{agent.agent_uid}</code>
              </Meta>
              <Meta label="Path">
                <code className="font-mono text-xs">{agent.agent_path}</code>
              </Meta>
              <Meta label="Framework">{agent.framework ?? "—"}</Meta>
              <Meta label="Type">{agent.agent_type ?? "—"}</Meta>
              <Meta label="Model">{agent.model ?? "—"}</Meta>
              <Meta label="Environment">{envName(agent.environment_id)}</Meta>
              <Meta label="Installation">
                <code className="font-mono text-xs">{agent.installation_id}</code>
              </Meta>
              <Meta label="First seen">
                <Timestamp value={agent.first_seen_at} />
              </Meta>
              <Meta label="Last seen">
                <Timestamp value={agent.last_seen_at} relative />
              </Meta>
            </dl>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Activity</CardTitle>
            <CardDescription>Last {range}</CardDescription>
          </CardHeader>
          <CardContent>
            {stats.error ? (
              <ErrorNotice error={stats.error} />
            ) : !stats.data ? (
              <Skeleton className="h-32" />
            ) : !s ? (
              <p className="text-sm text-muted-foreground">No activity from this agent in the selected window.</p>
            ) : (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <Stat label="Invocations" value={formatNumber(s.invocations)} />
                <Stat label="Runs" value={formatNumber(s.runs)} />
                <Stat label="Tool calls" value={formatNumber(s.tool_calls)} />
                <Stat label="Model calls" value={formatNumber(s.model_calls)} />
                <Stat label="Blocked" value={formatNumber(s.denials)} tone={s.denials ? "critical" : undefined} />
                <Stat label="Would be blocked" value={formatNumber(s.would_denials)} tone={s.would_denials ? "warning" : undefined} />
                <Stat label="Errors" value={formatNumber(s.errors)} tone={s.errors ? "critical" : undefined} />
                <Stat label="p95 duration" value={formatMs(s.p95_duration_ms)} />
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Connected agents</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <RelList title="Called by" items={parents} href={href} empty="Nothing calls this agent (it's a root agent)." />
            <RelList title="Calls" items={children} href={href} empty="No sub-agents or handoffs seen." />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Tools</CardTitle>
            <CardDescription>Tools this agent can call</CardDescription>
          </CardHeader>
          <CardContent className="px-0">
            {tools.length === 0 ? (
              <p className="px-4 text-sm text-muted-foreground">No tools discovered.</p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-4">Tool</TableHead>
                    <TableHead>Action</TableHead>
                    <TableHead className="pr-4">Protection</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {tools.map((t) => (
                    <TableRow key={t.id}>
                      <TableCell className="pl-4 font-mono text-xs">{t.tool_key}</TableCell>
                      <TableCell className="font-mono text-xs">{t.action}</TableCell>
                      <TableCell className="pr-4">
                        {t.protected ? (
                          <Badge variant="secondary">
                            <Lock aria-hidden /> Protected
                          </Badge>
                        ) : (
                          <span className="text-xs text-muted-foreground">Unprotected (logged only)</span>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader>
          <CardTitle>Rules that apply</CardTitle>
          <CardDescription>Rules for this agent or for all agents</CardDescription>
          <CardAction>
            <Button asChild variant="link" size="sm">
              <Link href={href("/policies")}>Manage policies</Link>
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent className="px-0">
          {policies.length === 0 ? (
            <p className="px-4 text-sm text-muted-foreground">No rules apply. Protected tools are blocked unless a rule allows them.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-4">Action</TableHead>
                  <TableHead>Tool</TableHead>
                  <TableHead>Resource</TableHead>
                  <TableHead>Applies to</TableHead>
                  <TableHead>Effect</TableHead>
                  <TableHead className="text-right">Priority</TableHead>
                  <TableHead className="pr-4">Enabled</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {policies.map((p) => (
                  <TableRow key={p.id}>
                    <TableCell className="pl-4 font-mono text-xs">{p.action}</TableCell>
                    <TableCell className="font-mono text-xs">{p.tool_key ?? "any"}</TableCell>
                    <TableCell className="font-mono text-xs">{p.resource_pattern ?? "*"}</TableCell>
                    <TableCell className="text-xs">
                      {p.agent_id ? "this agent" : "all agents"} · {envName(p.environment_id)}
                    </TableCell>
                    <TableCell>
                      <Badge variant={p.effect === "deny" ? "destructive" : "secondary"}>{p.effect}</Badge>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{p.priority}</TableCell>
                    <TableCell className="pr-4">{p.enabled ? "Yes" : <span className="text-muted-foreground">No</span>}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card className="mt-4">
        <CardHeader>
          <CardTitle>Recent policy decisions</CardTitle>
          <CardDescription>Latest 50 checks of protected tool calls</CardDescription>
        </CardHeader>
        <CardContent className="px-0">
          {recent_decisions.length === 0 ? (
            <p className="px-4 text-sm text-muted-foreground">No policy checks recorded for this agent.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-4">When</TableHead>
                  <TableHead>Action / tool</TableHead>
                  <TableHead>Outcome</TableHead>
                  <TableHead>Reason</TableHead>
                  <TableHead className="pr-4">Trace</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {recent_decisions.map((d) => (
                  <TableRow key={d.id} className={cn(d.decision === "DENY" && (d.enforced ? "bg-critical-soft/40" : "bg-warning-soft/50"))}>
                    <TableCell className="pl-4">
                      <Timestamp value={d.created_at} relative />
                    </TableCell>
                    <TableCell className="font-mono text-xs">
                      {d.action ?? "—"}
                      <div className="text-muted-foreground">{d.tool_key}</div>
                    </TableCell>
                    <TableCell>
                      <DecisionBadge decision={d.decision} enforced={d.enforced} />
                    </TableCell>
                    <TableCell className="font-mono text-xs">{d.reason_code ?? "—"}</TableCell>
                    <TableCell className="pr-4 font-mono text-xs">
                      {d.trace_id ? (
                        <Link className="underline-offset-4 hover:underline" href={href(`/traces/${d.trace_id}`)}>
                          {shortId(d.trace_id)}
                        </Link>
                      ) : (
                        "—"
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card className="mt-4">
        <CardHeader>
          <CardTitle>Latest events</CardTitle>
          <CardDescription>Last 50 in the selected window · metadata only, no prompts or replies</CardDescription>
        </CardHeader>
        <CardContent className="px-0">
          {events.error ? (
            <div className="px-4">
              <ErrorNotice error={events.error} onRetry={() => void events.mutate()} />
            </div>
          ) : !events.data ? (
            <TableSkeleton />
          ) : (
            <EventsTable items={events.data.items} empty="No events from this agent in the selected window." />
          )}
        </CardContent>
      </Card>
    </>
  );
}

function Meta({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "critical" | "warning" }) {
  return (
    <div>
      <p className="flex items-center gap-1 text-xs text-muted-foreground">
        {tone && <StatusBadge status={tone} label={label} className="h-auto border-0 bg-transparent px-0" />}
        {!tone && label}
      </p>
      <p className={cn("text-lg font-semibold tabular-nums", tone === "critical" && "text-critical-fg", tone === "warning" && "text-warning-fg")}>
        {value}
      </p>
    </div>
  );
}

function RelList({ title, items, href, empty }: { title: string; items: RelatedAgent[]; href: (p: string) => string; empty: string }) {
  return (
    <div>
      <h3 className="mb-1 text-xs font-medium text-muted-foreground">{title}</h3>
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ul className="space-y-1 text-sm">
          {items.map((r) => (
            <li key={`${r.id}-${r.relation_type}`} className="flex flex-wrap items-center gap-2">
              <Link className="font-medium underline-offset-4 hover:underline" href={href(`/agents/${r.id}`)}>
                {r.display_name || r.agent_path}
              </Link>
              <RelationBadge type={r.relation_type} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
