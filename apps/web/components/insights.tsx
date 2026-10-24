"use client";

import { ArrowRight, CheckCircle2, ChevronRight, XCircle } from "lucide-react";
import Link from "next/link";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { Finding, FindingSeverity, InsightCheck, Insights } from "@/lib/api";
import { formatRelative } from "@/lib/format";
import { SEVERITY, type ScopeQuery, withScope } from "@/lib/status";
import { cn } from "@/lib/utils";
import { SEVERITY_ICON, StatusBadge } from "./status";
import { useNow } from "./common";

const CHIP_ORDER: FindingSeverity[] = ["critical", "warning", "info"];

export function HealthBanner({
  insights,
  filter,
  onFilter,
}: {
  insights: Insights;
  filter: FindingSeverity | null;
  onFilter: (f: FindingSeverity | null) => void;
}) {
  const now = useNow(5_000);
  const s = insights.status;
  const Icon = SEVERITY_ICON[s];
  const updatedS = Math.max(0, Math.round((now - Date.parse(insights.generated_at)) / 1000));
  return (
    <Card className={cn("relative gap-0 overflow-hidden py-0", s !== "healthy" && "shadow-sm")}>
      <div className={cn("absolute inset-y-0 left-0 w-1.5", SEVERITY[s].stripe)} aria-hidden />
      <div className={cn("flex flex-wrap items-center gap-4 py-5 pl-6 pr-5", SEVERITY[s].tint)}>
        <div className={cn("flex size-12 items-center justify-center rounded-full bg-background shadow-xs", SEVERITY[s].solid)}>
          <Icon className="size-7" aria-hidden />
        </div>
        <div className="min-w-0 flex-1">
          <p className={cn("text-xs font-medium uppercase tracking-wide", SEVERITY[s].text)}>{SEVERITY[s].label}</p>
          <h2 className="text-xl font-semibold tracking-tight" aria-live="polite">
            {insights.headline}
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground" title={insights.generated_at}>
            Updated {updatedS < 60 ? `${updatedS}s ago` : formatRelative(insights.generated_at, now)} · checks run every minute
          </p>
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Filter findings by severity">
          {CHIP_ORDER.map((sev) => {
            const n = insights.counts[sev] ?? 0;
            const active = filter === sev;
            const ChipIcon = SEVERITY_ICON[sev];
            return (
              <button
                key={sev}
                type="button"
                aria-pressed={active}
                disabled={n === 0}
                onClick={() => onFilter(active ? null : sev)}
                className={cn(
                  "inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-sm font-medium transition-colors",
                  "disabled:cursor-default disabled:opacity-50",
                  n > 0 ? SEVERITY[sev].badge : "border-border bg-background text-muted-foreground",
                  active && "ring-2 ring-ring ring-offset-1 ring-offset-background",
                )}
              >
                <ChipIcon className="size-3.5" aria-hidden />
                <span className="tabular-nums">{n.toLocaleString()}</span>
                {SEVERITY[sev].label}
              </button>
            );
          })}
        </div>
      </div>
    </Card>
  );
}

export function FindingCard({ finding, scope }: { finding: Finding; scope: ScopeQuery }) {
  const sev = finding.severity;
  const Icon = SEVERITY_ICON[sev];
  return (
    <Card className="relative gap-0 overflow-hidden py-0">
      <div className={cn("absolute inset-y-0 left-0 w-1", SEVERITY[sev].stripe)} aria-hidden />
      <div className="flex flex-col gap-3 py-4 pl-5 pr-4 sm:flex-row sm:items-start">
        <Icon className={cn("mt-0.5 size-5 shrink-0", SEVERITY[sev].solid)} aria-hidden />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-medium">{finding.title}</h3>
            <StatusBadge status={sev} />
          </div>
          <p className="mt-1 text-sm text-muted-foreground">{finding.detail}</p>
          {finding.items.length > 0 && (
            <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Affected">
              {finding.items.map((it) => (
                <li key={it} className="max-w-full truncate rounded-md border bg-muted/60 px-2 py-0.5 font-mono text-xs">
                  {it}
                </li>
              ))}
              {finding.count !== null && finding.count > finding.items.length && finding.items.length >= 5 && (
                <li className="px-1 py-0.5 text-xs text-muted-foreground">and more</li>
              )}
            </ul>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-3 sm:flex-col sm:items-end">
          {finding.count !== null && finding.count > 0 && (
            <span className="text-2xl font-semibold tabular-nums leading-none">{finding.count.toLocaleString()}</span>
          )}
          <Button asChild size="sm" variant={sev === "critical" ? "default" : "outline"}>
            <Link href={withScope(finding.action.href, scope)}>
              {finding.action.label}
              <ArrowRight data-icon="inline-end" />
            </Link>
          </Button>
        </div>
      </div>
    </Card>
  );
}

export function FindingSection({
  title,
  hint,
  findings,
  scope,
}: {
  title: string;
  hint: string;
  findings: Finding[];
  scope: ScopeQuery;
}) {
  if (!findings.length) return null;
  const sev = findings[0].severity;
  const Icon = SEVERITY_ICON[sev];
  return (
    <section aria-label={title} className="space-y-2">
      <div className="flex items-baseline gap-2">
        <h2 className={cn("flex items-center gap-1.5 text-sm font-semibold", SEVERITY[sev].text)}>
          <Icon className="size-4" aria-hidden />
          {title} <span className="tabular-nums">({findings.length})</span>
        </h2>
        <p className="text-xs text-muted-foreground">{hint}</p>
      </div>
      <div className="space-y-2">
        {findings.map((f) => (
          <FindingCard key={f.id} finding={f} scope={scope} />
        ))}
      </div>
    </section>
  );
}

export function FyiAccordion({ findings, scope, defaultOpen }: { findings: Finding[]; scope: ScopeQuery; defaultOpen?: boolean }) {
  if (!findings.length) return null;
  return (
    <Accordion type="single" collapsible defaultValue={defaultOpen ? "fyi" : undefined} className="rounded-xl bg-card px-4 ring-1 ring-foreground/10">
      <AccordionItem value="fyi" className="border-0">
        <AccordionTrigger className="hover:no-underline">
          <span className="flex items-center gap-2">
            <StatusBadge status="info" count={findings.length} />
            <span className="text-sm font-normal text-muted-foreground">Context worth knowing, nothing broken</span>
          </span>
        </AccordionTrigger>
        <AccordionContent>
          <ul className="divide-y">
            {findings.map((f) => (
              <li key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{f.title}</p>
                  <p className="text-xs text-muted-foreground">{f.detail}</p>
                </div>
                <Button asChild variant="ghost" size="sm">
                  <Link href={withScope(f.action.href, scope)}>
                    {f.action.label}
                    <ChevronRight data-icon="inline-end" />
                  </Link>
                </Button>
              </li>
            ))}
          </ul>
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}

export function AllClear({ checks }: { checks: InsightCheck[] }) {
  return (
    <Card className="relative gap-0 overflow-hidden py-0">
      <div className={cn("absolute inset-y-0 left-0 w-1", SEVERITY.healthy.stripe)} aria-hidden />
      <div className="flex flex-col gap-4 py-5 pl-6 pr-5 sm:flex-row sm:items-start">
        <CheckCircle2 className="size-8 shrink-0 text-healthy" aria-hidden />
        <div className="min-w-0 flex-1">
          <h2 className="font-semibold">Nothing needs your attention</h2>
          <p className="text-sm text-muted-foreground">Every check below passed for the selected window.</p>
          {checks.length > 0 && (
            <ul className="mt-3 grid gap-1.5 sm:grid-cols-2" aria-label="Health checks">
              {checks.map((c) => (
                <li key={c.id} className="flex items-center gap-2 text-sm">
                  {c.status === "pass" ? (
                    <CheckCircle2 className="size-4 text-healthy" aria-label="Passed" />
                  ) : (
                    <XCircle className="size-4 text-critical" aria-label="Failed" />
                  )}
                  {c.label}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Card>
  );
}
