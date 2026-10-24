"use client";

import { AlertOctagon, AlertTriangle, CheckCircle2, Info, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { SEVERITY, type Severity, toSeverity } from "@/lib/status";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

export const SEVERITY_ICON: Record<Severity, LucideIcon> = {
  critical: AlertOctagon,
  warning: AlertTriangle,
  healthy: CheckCircle2,
  info: Info,
};

export function StatusIcon({ status, className }: { status: string; className?: string }) {
  const s = toSeverity(status);
  const Icon = SEVERITY_ICON[s];
  return <Icon className={cn("size-4 shrink-0", SEVERITY[s].solid, className)} aria-hidden />;
}

/** Colour + icon + text, always. `label` overrides the default wording ("Needs fix", ...). */
export function StatusBadge({
  status,
  label,
  className,
  count,
}: {
  status: string;
  label?: string;
  className?: string;
  count?: number;
}) {
  const s = toSeverity(status);
  const Icon = SEVERITY_ICON[s];
  return (
    <span
      className={cn(
        "inline-flex h-5 shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2 text-xs font-medium",
        SEVERITY[s].badge,
        className,
      )}
    >
      <Icon className="size-3" aria-hidden />
      {label ?? SEVERITY[s].label}
      {count !== undefined && <span className="tabular-nums">· {count.toLocaleString()}</span>}
    </span>
  );
}

/**
 * Compact row indicator: dot + short text, reason in a tooltip. `status="none"` renders a neutral
 * dot for rows with no data in the window.
 */
export function StatusDot({
  status,
  reason,
  showLabel = true,
}: {
  status: string | "none";
  reason?: string;
  showLabel?: boolean;
}) {
  const none = status === "none";
  const s = toSeverity(status);
  const label = none ? "No activity" : SEVERITY[s].label;
  const Icon = none ? null : SEVERITY_ICON[s];
  const body = (
    <span className="inline-flex items-center gap-1.5 text-xs" tabIndex={reason ? 0 : undefined}>
      {Icon ? (
        <Icon className={cn("size-3.5", SEVERITY[s].solid)} aria-hidden />
      ) : (
        <span className="size-2 rounded-full bg-muted-foreground/40" aria-hidden />
      )}
      <span className={cn(showLabel ? "" : "sr-only", none ? "text-muted-foreground" : SEVERITY[s].text)}>{label}</span>
      {reason && <span className="sr-only">: {reason}</span>}
    </span>
  );
  if (!reason) return body;
  return (
    <Tooltip>
      <TooltipTrigger asChild>{body}</TooltipTrigger>
      <TooltipContent>{reason}</TooltipContent>
    </Tooltip>
  );
}

/** Small numeric count pill for nav items (colour + number + sr-only wording). */
export function CountPill({ count, severity }: { count: number; severity: "critical" | "warning" }) {
  return (
    <span
      className={cn(
        "ml-auto inline-flex h-5 min-w-5 items-center justify-center gap-0.5 rounded-full border px-1.5 text-[11px] font-semibold tabular-nums",
        SEVERITY[severity].badge,
      )}
    >
      {severity === "critical" ? <AlertOctagon className="size-3" aria-hidden /> : <AlertTriangle className="size-3" aria-hidden />}
      {count}
      <span className="sr-only"> {count === 1 ? "item" : "items"} {SEVERITY[severity].label.toLowerCase()}</span>
    </span>
  );
}
