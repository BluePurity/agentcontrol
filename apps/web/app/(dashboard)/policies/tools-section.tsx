"use client";

import { Lock, LockOpen, Plus, X } from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";
import type { SWRResponse } from "swr";
import { toast } from "sonner";
import { ErrorNotice, TableSkeleton } from "@/components/common";
import { StatusBadge, StatusDot } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type ApiError, type Policy, type ToolAnalytics, type ToolListItem, api, endpoints, paths } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { useApi, useScope } from "@/lib/scope";
import { RISKY_TOOL, SEVERITY, isEffectivelyProtected, severityRank } from "@/lib/status";
import { cn } from "@/lib/utils";

const ACTION_RE = /^[A-Za-z0-9_.\-:/]+$/;
const ARG_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;
const PATTERN_RE = /^[A-Za-z0-9_.\-:/*?]+$/;

interface ToolHealth {
  status: string;
  reason: string;
}

/** Combine activity health with configuration risk; the worst one wins. */
function toolHealth(
  t: ToolListItem,
  protectedNow: boolean,
  activity: ToolHealth | undefined,
  allowed: Set<string>,
): ToolHealth {
  const candidates: ToolHealth[] = [];
  if (activity) candidates.push(activity);
  if (!protectedNow && RISKY_TOOL.test(t.tool_key)) {
    candidates.push({ status: "warning", reason: "High-risk tool is unprotected: any agent can call it" });
  }
  if (t.protected && !allowed.has(t.action)) {
    candidates.push({ status: "warning", reason: "Protected but no allow rule, so every call is blocked" });
  }
  if (!candidates.length) return { status: "none", reason: "No calls in the selected window" };
  return candidates.sort((a, b) => severityRank(a.status) - severityRank(b.status))[0];
}

export function ToolsSection({ tools, policies }: { tools: SWRResponse<ToolListItem[], ApiError>; policies?: Policy[] }) {
  const { canEdit, project, range, envId } = useScope();
  const usage = useApi<ToolAnalytics>(endpoints.analytics(project.id, "tools", { range, environment_id: envId }));
  const [onlyIssues, setOnlyIssues] = useState(false);

  const rows = useMemo(() => {
    const byName = new Map((usage.data?.tools ?? []).map((r) => [r.tool_name, r]));
    const allowed = new Set((policies ?? []).filter((p) => p.enabled && p.effect === "allow").map((p) => p.action));
    const out = (tools.data ?? []).map((t) => {
      // Protected via Protect(...) in app code: the backend reports tools the SDK sends for policy checks.
      const viaCode = !isEffectivelyProtected(t, project.protected_tool_patterns) && Boolean(t.protected_in_sdk);
      const prot = viaCode || isEffectivelyProtected(t, project.protected_tool_patterns);
      const stats = byName.get(t.tool_key);
      return { tool: t, prot, viaCode, stats, health: toolHealth(t, prot, stats?.health, allowed) };
    });
    const rank = (s: string) => (s === "none" ? 3.5 : severityRank(s));
    return out.sort((a, b) => rank(a.health.status) - rank(b.health.status) || a.tool.tool_key.localeCompare(b.tool.tool_key));
  }, [tools.data, usage.data, policies, project.protected_tool_patterns]);

  const issues = rows.filter((r) => r.health.status === "critical" || r.health.status === "warning");
  const visible = onlyIssues ? issues : rows;

  return (
    <Card id="tools" className="scroll-mt-20">
      <CardHeader>
        <CardTitle>Tools</CardTitle>
        <CardDescription>
          Protected tools need an allow rule before each call; unprotected tools are only logged.{" "}
          {issues.length > 0 && `${issues.length} need a look.`}
        </CardDescription>
        <CardAction className="flex items-center gap-2">
          <Switch id="tools-only-issues" checked={onlyIssues} onCheckedChange={setOnlyIssues} />
          <Label htmlFor="tools-only-issues">Show only issues</Label>
        </CardAction>
      </CardHeader>
      <CardContent className="px-0">
        {tools.error ? (
          <div className="px-4">
            <ErrorNotice error={tools.error} title="Couldn't load tools" onRetry={() => void tools.mutate()} />
          </div>
        ) : !tools.data ? (
          <TableSkeleton rows={4} />
        ) : tools.data.length === 0 ? (
          <p className="px-4 text-sm text-muted-foreground">No tools discovered yet. They appear after the SDK syncs your app.</p>
        ) : visible.length === 0 ? (
          <p className="px-4 text-sm text-muted-foreground">No tools with issues.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Health</TableHead>
                <TableHead>Tool</TableHead>
                <TableHead>Protection</TableHead>
                <TableHead>Action name</TableHead>
                <TableHead>Resource argument</TableHead>
                <TableHead className="text-right">Calls</TableHead>
                <TableHead className="text-right">Agents</TableHead>
                <TableHead className="pr-4">
                  <span className="sr-only">Save</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((r) => (
                <ToolRow
                  key={`${r.tool.id}-${r.tool.protected}-${r.tool.action}-${r.tool.resource_arg}`}
                  tool={r.tool}
                  effectivelyProtected={r.prot}
                  viaCode={r.viaCode}
                  health={r.health}
                  calls={r.stats?.calls}
                  canEdit={canEdit}
                  onSaved={() => tools.mutate()}
                />
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function ToolRow({
  tool,
  effectivelyProtected,
  viaCode,
  health,
  calls,
  canEdit,
  onSaved,
}: {
  tool: ToolListItem;
  effectivelyProtected: boolean;
  viaCode: boolean;
  health: ToolHealth;
  calls?: number;
  canEdit: boolean;
  onSaved: () => Promise<unknown>;
}) {
  const { project } = useScope();
  const [prot, setProt] = useState(tool.protected);
  const [action, setAction] = useState(tool.action);
  const [arg, setArg] = useState(tool.resource_arg ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const dirty = prot !== tool.protected || action !== tool.action || arg !== (tool.resource_arg ?? "");
  const valid = ACTION_RE.test(action) && (arg === "" || ARG_RE.test(arg));
  const risky = !effectivelyProtected && RISKY_TOOL.test(tool.tool_key);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await api.patch(paths.tool(project.id, tool.id), {
        protected: prot,
        action,
        ...(arg ? { resource_arg: arg } : { clear_resource_arg: true }),
      });
      toast.success(`${tool.tool_key} saved`);
      await onSaved();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  const tint = health.status === "critical" || health.status === "warning" ? SEVERITY[health.status].tint : undefined;
  return (
    <>
      <TableRow className={cn(tint)}>
        <TableCell className="pl-4">
          <StatusDot status={health.status} reason={health.reason} />
        </TableCell>
        <TableCell>
          <span className="font-mono text-xs">{tool.tool_key}</span>
          {tool.kind && <div className="text-[11px] text-muted-foreground">{tool.kind}</div>}
        </TableCell>
        <TableCell>
          <div className="flex items-center gap-2">
            <Switch checked={prot} onCheckedChange={setProt} disabled={!canEdit} aria-label={`Protect ${tool.tool_key}`} />
            {effectivelyProtected ? (
              <span className="inline-flex items-center gap-1 text-xs">
                <Lock className="size-3.5" aria-hidden /> Protected
                {!tool.protected && <span className="text-muted-foreground">{viaCode ? "(in app code)" : "(name pattern)"}</span>}
              </span>
            ) : risky ? (
              <StatusBadge status="warning" label="Unprotected" />
            ) : (
              <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                <LockOpen className="size-3.5" aria-hidden /> Unprotected
              </span>
            )}
          </div>
        </TableCell>
        <TableCell>
          <Input
            aria-label={`Action name for ${tool.tool_key}`}
            className="h-7 min-w-36 font-mono text-xs"
            value={action}
            disabled={!canEdit}
            aria-invalid={!ACTION_RE.test(action)}
            onChange={(e) => setAction(e.target.value)}
          />
        </TableCell>
        <TableCell>
          <Input
            aria-label={`Resource argument for ${tool.tool_key}`}
            className="h-7 min-w-28 font-mono text-xs"
            placeholder="(none)"
            value={arg}
            disabled={!canEdit}
            aria-invalid={arg !== "" && !ARG_RE.test(arg)}
            onChange={(e) => setArg(e.target.value)}
          />
        </TableCell>
        <TableCell className="text-right tabular-nums">{calls === undefined ? "—" : formatNumber(calls)}</TableCell>
        <TableCell className="text-right tabular-nums">{tool.agent_count}</TableCell>
        <TableCell className="pr-4">
          {canEdit && dirty && (
            <Button size="sm" disabled={!valid || busy} onClick={save}>
              {busy ? "Saving…" : "Save"}
            </Button>
          )}
        </TableCell>
      </TableRow>
      {error ? (
        <TableRow>
          <TableCell colSpan={8} className="px-4">
            <ErrorNotice error={error} title="Tool not saved" />
          </TableCell>
        </TableRow>
      ) : null}
    </>
  );
}

export function PatternsEditor() {
  const { project, canEdit, refreshProjects } = useScope();
  const [patterns, setPatterns] = useState<string[]>(project.protected_tool_patterns);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [synced, setSynced] = useState(project.protected_tool_patterns);
  if (synced !== project.protected_tool_patterns) {
    setSynced(project.protected_tool_patterns);
    setPatterns(project.protected_tool_patterns);
  }
  const dirty = JSON.stringify(patterns) !== JSON.stringify(project.protected_tool_patterns);
  const draftValid = PATTERN_RE.test(draft) && draft.length <= 128;

  function add(e: FormEvent) {
    e.preventDefault();
    const v = draft.trim();
    if (!PATTERN_RE.test(v) || patterns.includes(v) || patterns.length >= 50) return;
    setPatterns([...patterns, v]);
    setDraft("");
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await api.patch(paths.project(project.id), { protected_tool_patterns: patterns });
      await refreshProjects();
      toast.success("Patterns saved");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Auto-protect by name</CardTitle>
        <CardDescription>Tools whose names match these patterns (* and ?) are protected automatically, including new ones.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <ul className="flex flex-wrap gap-1.5" aria-label="Patterns">
          {patterns.length === 0 && <li className="text-sm text-muted-foreground">No patterns yet. Example: payments.*</li>}
          {patterns.map((p) => (
            <li key={p} className="inline-flex items-center gap-1 rounded-full border bg-muted/60 py-0.5 pl-2.5 pr-1 font-mono text-xs">
              {p}
              {canEdit && (
                <button
                  type="button"
                  className="rounded-full p-0.5 hover:bg-muted"
                  aria-label={`Remove pattern ${p}`}
                  onClick={() => setPatterns(patterns.filter((x) => x !== p))}
                >
                  <X className="size-3" aria-hidden />
                </button>
              )}
            </li>
          ))}
        </ul>
        {canEdit && (
          <>
            <form onSubmit={add} className="flex max-w-md gap-2">
              <Input
                aria-label="New pattern"
                className="font-mono text-xs"
                placeholder="payments.*"
                value={draft}
                maxLength={128}
                onChange={(e) => setDraft(e.target.value)}
                aria-invalid={!!draft && !draftValid}
              />
              <Button type="submit" variant="outline" disabled={!draftValid || patterns.length >= 50}>
                <Plus /> Add
              </Button>
            </form>
            {draft && !draftValid && <p className="text-xs text-destructive">Use letters, digits, _ . - : / and the wildcards * ?</p>}
            <div className="flex items-center gap-2">
              <Button disabled={!dirty || busy} onClick={save}>
                {busy ? "Saving…" : "Save patterns"}
              </Button>
              {dirty && (
                <Button variant="ghost" onClick={() => setPatterns(project.protected_tool_patterns)}>
                  Reset
                </Button>
              )}
            </div>
          </>
        )}
        {error ? <ErrorNotice error={error} title="Patterns not saved" /> : null}
      </CardContent>
    </Card>
  );
}
