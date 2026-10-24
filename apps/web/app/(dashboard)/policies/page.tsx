"use client";

import { History, Pencil, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { EmptyState, ErrorNotice, PageHeader, ReadOnlyHint, TableSkeleton, Timestamp } from "@/components/common";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { StatusBadge } from "@/components/status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import {
  type AgentList,
  type Environment,
  type Member,
  type Policy,
  type PolicyList,
  type PolicyRevision,
  type ToolListItem,
  api,
  endpoints,
  paths,
} from "@/lib/api";
import { shortId } from "@/lib/format";
import { useApi, useScope } from "@/lib/scope";
import { PolicyForm } from "./policy-form";
import { PatternsEditor, ToolsSection } from "./tools-section";

export default function PoliciesPage() {
  const { project, canEdit } = useScope();
  const policies = useApi<PolicyList>(endpoints.policies(project.id));
  const agents = useApi<AgentList>(endpoints.agents(project.id));
  const tools = useApi<ToolListItem[]>(endpoints.tools(project.id));
  const members = useApi<Member[]>(endpoints.members(project.organization_id));

  const [editing, setEditing] = useState<Policy | "new" | null>(null);
  const [deleting, setDeleting] = useState<Policy | null>(null);
  const [history, setHistory] = useState<Policy | null>(null);

  // Finding links use /policies#tools; scroll once data has rendered.
  const toolsReady = !!tools.data;
  useEffect(() => {
    if (toolsReady && window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
  }, [toolsReady]);

  const agentName = (id: string | null) => {
    if (!id) return "Any agent";
    const a = agents.data?.agents.find((x) => x.id === id);
    return a ? a.display_name || a.agent_path : shortId(id);
  };
  const envName = (id: string | null) => (id ? (project.environments.find((e) => e.id === id)?.name ?? shortId(id)) : "All");
  const userEmail = (id: string | null, email?: string | null) =>
    email ?? (id ? (members.data?.find((m) => m.user_id === id)?.email ?? shortId(id)) : "—");

  return (
    <>
      <PageHeader
        title="Policies"
        description="Decide which agents may use protected tools, and whether denials are enforced or only recorded."
        actions={canEdit ? undefined : <ReadOnlyHint />}
      />

      <div className="space-y-4">
        <EnforcementModes />

        <Card>
          <CardHeader>
            <CardTitle>Rules</CardTitle>
            <CardDescription>
              A protected tool runs only if an enabled allow rule matches; a matching deny always wins. Policy version{" "}
              {policies.data?.policy_version ?? project.policy_version}.
            </CardDescription>
            <CardAction>
              <Button disabled={!canEdit} onClick={() => setEditing("new")}>
                <Plus /> New rule
              </Button>
            </CardAction>
          </CardHeader>
          <CardContent className="px-0">
            {policies.error ? (
              <div className="px-4">
                <ErrorNotice error={policies.error} title="Couldn't load rules" onRetry={() => void policies.mutate()} />
              </div>
            ) : !policies.data ? (
              <TableSkeleton />
            ) : policies.data.policies.length === 0 ? (
              <EmptyState
                icon={<ShieldCheck className="size-8" aria-hidden />}
                title="No rules yet"
                action={
                  canEdit ? (
                    <Button onClick={() => setEditing("new")}>
                      <Plus /> Create the first rule
                    </Button>
                  ) : undefined
                }
              >
                Without rules every protected tool call is blocked (enforce) or recorded as &ldquo;would be blocked&rdquo; (observe).
              </EmptyState>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-4">Agent</TableHead>
                    <TableHead>Action</TableHead>
                    <TableHead>Tool</TableHead>
                    <TableHead>Resource</TableHead>
                    <TableHead>Environment</TableHead>
                    <TableHead>Effect</TableHead>
                    <TableHead className="text-right">Priority</TableHead>
                    <TableHead>Enabled</TableHead>
                    <TableHead className="text-right">Version</TableHead>
                    <TableHead>Last change</TableHead>
                    <TableHead className="pr-4">
                      <span className="sr-only">Actions</span>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {policies.data.policies.map((p) => (
                    <TableRow key={p.id}>
                      <TableCell className="pl-4">{agentName(p.agent_id)}</TableCell>
                      <TableCell className="font-mono text-xs">{p.action}</TableCell>
                      <TableCell className="font-mono text-xs">{p.tool_key ?? "any"}</TableCell>
                      <TableCell className="font-mono text-xs">{p.resource_pattern ?? "*"}</TableCell>
                      <TableCell>{envName(p.environment_id)}</TableCell>
                      <TableCell>
                        <Badge variant={p.effect === "deny" ? "destructive" : "secondary"}>{p.effect === "deny" ? "Deny" : "Allow"}</Badge>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{p.priority.toLocaleString()}</TableCell>
                      <TableCell>{p.enabled ? "Yes" : <span className="text-muted-foreground">No</span>}</TableCell>
                      <TableCell className="text-right tabular-nums">v{p.version}</TableCell>
                      <TableCell className="text-xs">
                        <Timestamp value={p.updated_at} relative />
                        <div className="text-muted-foreground">{userEmail(p.updated_by)}</div>
                      </TableCell>
                      <TableCell className="pr-4">
                        <div className="flex justify-end gap-0.5">
                          <IconAction label={`History of ${p.action} rule`} onClick={() => setHistory(p)}>
                            <History />
                          </IconAction>
                          <IconAction label={`Edit ${p.action} rule`} disabled={!canEdit} onClick={() => setEditing(p)}>
                            <Pencil />
                          </IconAction>
                          <IconAction label={`Delete ${p.action} rule`} disabled={!canEdit} onClick={() => setDeleting(p)}>
                            <Trash2 className="text-destructive" />
                          </IconAction>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <ToolsSection tools={tools} policies={policies.data?.policies} />
        <PatternsEditor />
      </div>

      {editing && (
        <PolicyForm
          policy={editing === "new" ? null : editing}
          agents={agents.data?.agents ?? []}
          tools={tools.data ?? []}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null);
            await policies.mutate();
          }}
        />
      )}

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        title="Delete this rule?"
        confirmLabel="Delete rule"
        successMessage="Rule deleted"
        onConfirm={async () => {
          if (!deleting) return;
          await api.del(paths.policy(project.id, deleting.id));
          await policies.mutate();
        }}
      >
        {deleting && (
          <p>
            {deleting.effect === "allow" ? "Allow" : "Deny"} <code className="font-mono">{deleting.action}</code> for {agentName(deleting.agent_id)}.
            SDKs pick up the change within their cache time. If this was an allow rule, matching calls will start being blocked.
          </p>
        )}
      </ConfirmDialog>

      <RevisionsSheet policy={history} onClose={() => setHistory(null)} userEmail={userEmail} />
    </>
  );
}

function IconAction({
  label,
  children,
  onClick,
  disabled,
}: {
  label: string;
  children: React.ReactNode;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span>
          <Button size="icon-sm" variant="ghost" aria-label={label} onClick={onClick} disabled={disabled}>
            {children}
          </Button>
        </span>
      </TooltipTrigger>
      <TooltipContent>{disabled ? "Needs admin or owner role" : label}</TooltipContent>
    </Tooltip>
  );
}

function EnforcementModes() {
  const { project, canEdit, refreshProjects } = useScope();
  const [pending, setPending] = useState<Environment | null>(null);
  const toMode = pending?.enforcement_mode === "enforce" ? "observe" : "enforce";
  const isProd = (e: Environment) => /prod/i.test(e.name);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Enforcement</CardTitle>
        <CardDescription>
          Enforce blocks denied tool calls. Observe lets them run and records &ldquo;would be blocked&rdquo; so you can test rules safely.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y">
          {project.environments.map((e) => (
            <li key={e.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{e.name}</span>
                {isProd(e) && <Badge variant="outline">production</Badge>}
                {e.enforcement_mode === "enforce" ? (
                  <StatusBadge status="healthy" label="Enforcing" />
                ) : (
                  <StatusBadge status="warning" label="Observe only — nothing blocked" />
                )}
              </div>
              <div className="flex items-center gap-2">
                <label htmlFor={`mode-${e.id}`} className="text-xs text-muted-foreground">
                  Enforce
                </label>
                <Switch
                  id={`mode-${e.id}`}
                  checked={e.enforcement_mode === "enforce"}
                  disabled={!canEdit}
                  aria-label={`Enforce policies in ${e.name}`}
                  onCheckedChange={() => setPending(e)}
                />
              </div>
            </li>
          ))}
        </ul>
      </CardContent>
      <ConfirmDialog
        open={!!pending}
        onClose={() => setPending(null)}
        title={`Switch ${pending?.name ?? ""} to ${toMode} mode?`}
        confirmLabel={`Switch to ${toMode}`}
        successMessage={`${pending?.name ?? "Environment"} switched to ${toMode}`}
        onConfirm={async () => {
          if (!pending) return;
          await api.patch(paths.environment(project.id, pending.id), { enforcement_mode: toMode });
          await refreshProjects();
        }}
      >
        {pending && (
          <>
            {toMode === "enforce" ? (
              <p>
                Protected tool calls without a matching allow rule will be <strong>blocked</strong> in <strong>{pending.name}</strong>. Agents relying
                on those tools will start failing those calls.
              </p>
            ) : (
              <p>
                Policies will <strong>stop blocking</strong> anything in <strong>{pending.name}</strong>. Denials are only recorded as &ldquo;would be
                blocked&rdquo;, so any agent can use protected tools.
              </p>
            )}
            {isProd(pending) && (
              <p className="rounded-md border border-critical-line bg-critical-soft px-3 py-2 text-critical-fg">
                This looks like <strong>production</strong>. Live traffic changes as soon as SDKs refresh policy (within their cache time). The
                change is recorded in the audit log.
              </p>
            )}
          </>
        )}
      </ConfirmDialog>
    </Card>
  );
}

function RevisionsSheet({
  policy,
  onClose,
  userEmail,
}: {
  policy: Policy | null;
  onClose: () => void;
  userEmail: (id: string | null, email?: string | null) => string;
}) {
  const { project } = useScope();
  const revs = useApi<PolicyRevision[]>(policy ? endpoints.policyRevisions(project.id, policy.id) : null);
  return (
    <Sheet open={!!policy} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
        <SheetHeader>
          <SheetTitle>Rule history</SheetTitle>
          <SheetDescription>{policy ? `${policy.effect} ${policy.action} · now at v${policy.version}` : ""}</SheetDescription>
        </SheetHeader>
        <div className="px-4 pb-6">
          {revs.error ? (
            <ErrorNotice error={revs.error} />
          ) : !revs.data ? (
            <TableSkeleton rows={3} />
          ) : revs.data.length === 0 ? (
            <p className="text-sm text-muted-foreground">No changes recorded.</p>
          ) : (
            <ol className="space-y-3">
              {revs.data.map((r) => (
                <li key={`${r.version}-${r.created_at}`} className="rounded-lg border p-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">
                      v{r.version} · {r.change_type}
                    </span>
                    <Timestamp value={r.created_at} relative className="text-xs text-muted-foreground" />
                  </div>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    by {userEmail(r.changed_by, r.changed_by_email)} · project policy v{r.project_policy_version}
                  </p>
                  <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-0.5 font-mono text-xs">
                    {(["effect", "action", "tool_key", "resource_pattern", "agent_id", "environment_id", "priority", "enabled", "description"] as const).map(
                      (k) => (
                        <div key={k} className="contents">
                          <dt className="text-muted-foreground">{k}</dt>
                          <dd className="break-all">{r.snapshot[k] === null || r.snapshot[k] === undefined ? "—" : String(r.snapshot[k])}</dd>
                        </div>
                      ),
                    )}
                  </dl>
                </li>
              ))}
            </ol>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
