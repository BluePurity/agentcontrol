"use client";

import { GitBranch, Search } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useMemo, useState } from "react";
import { EmptyState, ErrorNotice, PageHeader, TableSkeleton, Timestamp } from "@/components/common";
import { SimpleSelect } from "@/components/simple-select";
import { StatusBadge, StatusDot } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type RunList, type RunRow, endpoints } from "@/lib/api";
import { formatMs, formatNumber, shortId } from "@/lib/format";
import { useApi, useScope } from "@/lib/scope";
import { SEVERITY, runHealth } from "@/lib/status";
import { cn } from "@/lib/utils";

const FILTERS = ["all", "issues", "error", "denied", "would"] as const;
type Filter = (typeof FILTERS)[number];

function matches(r: RunRow, f: Filter): boolean {
  switch (f) {
    case "error":
      return r.status === "error" || r.errors > 0;
    case "denied":
      return r.denials > 0;
    case "would":
      return r.would_denials > 0;
    case "issues":
      return runHealth(r).status !== "healthy";
    default:
      return true;
  }
}

export default function TracesPage() {
  const { project, envId, range, href } = useScope();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const raw = params.get("status");
  const filter: Filter = FILTERS.includes(raw as Filter) ? (raw as Filter) : "all";
  const runs = useApi<RunList>(endpoints.analytics(project.id, "runs", { range, environment_id: envId, limit: 200 }));
  const [query, setQuery] = useState("");
  const [goto, setGoto] = useState("");

  const setFilter = (f: string) => {
    const q = new URLSearchParams(params.toString());
    if (f === "all") q.delete("status");
    else q.set("status", f);
    router.replace(`${pathname}?${q.toString()}`);
  };

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (runs.data?.runs ?? []).filter(
      (r) => matches(r, filter) && (!q || `${r.trace_id} ${r.root_run_id ?? ""} ${r.root_agent_path ?? ""}`.toLowerCase().includes(q)),
    );
  }, [runs.data, filter, query]);
  const problemCount = (runs.data?.runs ?? []).filter((r) => runHealth(r).status !== "healthy").length;

  function openTrace(e: FormEvent) {
    e.preventDefault();
    const id = goto.trim();
    if (/^[A-Za-z0-9-]{1,64}$/.test(id)) router.push(href(`/traces/${id}`));
  }

  return (
    <>
      <PageHeader
        title="Traces"
        description="Each run step by step across agents, models and tools. Red rows failed, amber rows had actions blocked."
        actions={
          <form onSubmit={openTrace} className="flex items-center gap-2">
            <Input aria-label="Open trace by id" className="w-52" placeholder="Paste a trace id…" value={goto} onChange={(e) => setGoto(e.target.value)} />
            <Button type="submit" variant="outline">
              Open
            </Button>
          </form>
        }
      />
      <Card className="py-0">
        <div className="flex flex-wrap items-center gap-2 border-b p-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 size-4 text-muted-foreground" aria-hidden />
            <Input aria-label="Search runs" className="w-64 pl-8" placeholder="Search trace, run or agent" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
          <SimpleSelect
            aria-label="Filter by outcome"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "all", label: "All runs" },
              { value: "issues", label: "Any problem" },
              { value: "error", label: "Failed" },
              { value: "denied", label: "Had blocked actions" },
              { value: "would", label: "Would be blocked (observe)" },
            ]}
          />
          {runs.data && (
            <span className="text-xs text-muted-foreground">
              Showing {formatNumber(rows.length)} of {formatNumber(runs.data.runs.length)} latest runs
              {problemCount > 0 && filter === "all" && (
                <>
                  {" · "}
                  <button type="button" className="underline underline-offset-4" onClick={() => setFilter("issues")}>
                    {formatNumber(problemCount)} with problems
                  </button>
                </>
              )}
            </span>
          )}
        </div>
        <CardContent className="px-0">
          {runs.error ? (
            <div className="p-4">
              <ErrorNotice error={runs.error} title="Couldn't load runs" onRetry={() => void runs.mutate()} />
            </div>
          ) : !runs.data ? (
            <TableSkeleton rows={8} />
          ) : runs.data.runs.length === 0 ? (
            <EmptyState icon={<GitBranch className="size-8" aria-hidden />} title="No runs in this window">
              Runs appear once your app finishes a request with the SDK installed. Try a longer time range.
            </EmptyState>
          ) : rows.length === 0 ? (
            <EmptyState title="No runs match these filters">
              <Button variant="link" onClick={() => setFilter("all")}>
                Show all runs
              </Button>
            </EmptyState>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-4">Outcome</TableHead>
                  <TableHead>Started</TableHead>
                  <TableHead>Entry agent</TableHead>
                  <TableHead className="text-right">Duration</TableHead>
                  <TableHead className="text-right">Agents</TableHead>
                  <TableHead className="text-right">Tool calls</TableHead>
                  <TableHead>Policy</TableHead>
                  <TableHead className="text-right">Errors</TableHead>
                  <TableHead className="pr-4">Trace</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => {
                  const h = runHealth(r);
                  return (
                    <TableRow key={r.trace_id} className={cn(h.status !== "healthy" && SEVERITY[h.status].tint)}>
                      <TableCell className="pl-4">
                        <StatusDot status={h.status} reason={h.reason} />
                      </TableCell>
                      <TableCell>
                        <Timestamp value={r.started_at} relative />
                      </TableCell>
                      <TableCell className="font-mono text-xs">{r.root_agent_path ?? "—"}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.duration_ms === null ? <span className="text-muted-foreground">running?</span> : formatMs(r.duration_ms)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatNumber(r.agents)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatNumber(r.tool_calls)}</TableCell>
                      <TableCell>
                        <span className="inline-flex flex-wrap gap-1">
                          {r.denials > 0 && <StatusBadge status="critical" label={`${r.denials} blocked`} />}
                          {r.would_denials > 0 && <StatusBadge status="warning" label={`${r.would_denials} would block`} />}
                          {r.denials + r.would_denials === 0 && <span className="text-muted-foreground">—</span>}
                        </span>
                      </TableCell>
                      <TableCell className={cn("text-right tabular-nums", r.errors > 0 && "text-critical-fg")}>{formatNumber(r.errors)}</TableCell>
                      <TableCell className="pr-4 font-mono text-xs">
                        <Link className="underline-offset-4 hover:underline" href={href(`/traces/${r.trace_id}`)} title={r.trace_id}>
                          {shortId(r.trace_id, 12)}
                        </Link>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </>
  );
}
