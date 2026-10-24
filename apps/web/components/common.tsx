"use client";

import { AlertCircle, Check, Copy, Lock, RefreshCw } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { ApiError } from "@/lib/api";
import { formatLocal, formatRelative, formatUtc } from "@/lib/format";
import { cn } from "@/lib/utils";

export function PageHeader({ title, description, actions }: { title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function SectionTitle({ children, hint, id }: { children: ReactNode; hint?: ReactNode; id?: string }) {
  return (
    <div className="mb-2 flex flex-wrap items-baseline gap-x-2" id={id}>
      <h2 className="text-sm font-semibold">{children}</h2>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function describe(error: unknown) {
  if (error instanceof ApiError) {
    return {
      message: error.status === 403 ? `Permission denied: ${error.detail}` : error.detail,
      status: error.status || null,
      requestId: error.requestId,
    };
  }
  return { message: error instanceof Error ? error.message : "Something went wrong", status: null, requestId: null };
}

export function errorMessage(error: unknown): string {
  const d = describe(error);
  return d.requestId ? `${d.message} (request id ${d.requestId})` : d.message;
}

/** Error with HTTP status and request id when available. */
export function ErrorNotice({ error, title = "Something went wrong", onRetry }: { error: unknown; title?: string; onRetry?: () => void }) {
  const d = describe(error);
  return (
    <Alert variant="destructive">
      <AlertCircle aria-hidden />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <p className="break-words">{d.message}</p>
        {(d.status || d.requestId) && (
          <p className="font-mono text-[11px] opacity-80">
            {d.status ? `HTTP ${d.status}` : ""}
            {d.requestId ? ` · request id ${d.requestId}` : ""}
          </p>
        )}
        {onRetry && (
          <Button size="sm" variant="outline" className="mt-2" onClick={onRetry}>
            <RefreshCw /> Retry
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}

export function ReadOnlyHint({ children }: { children?: ReactNode }) {
  return (
    <p className="inline-flex items-center gap-1.5 rounded-md border bg-muted/50 px-2.5 py-1.5 text-xs text-muted-foreground">
      <Lock className="size-3.5" aria-hidden />
      {children ?? "View only. Editing needs the admin or owner role."}
    </p>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  action,
  className,
}: {
  icon?: ReactNode;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 px-4 py-10 text-center", className)}>
      {icon && <div className="text-muted-foreground">{icon}</div>}
      <p className="text-sm font-medium">{title}</p>
      {children && <div className="max-w-md text-sm text-muted-foreground">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function TableSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-2 p-4" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-8 w-full" />
      ))}
    </div>
  );
}

/** Re-render every `ms` so relative times stay current. */
export function useNow(ms = 15_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(t);
  }, [ms]);
  return now;
}

/** Local or relative time, with the exact UTC value in a tooltip. */
export function Timestamp({
  value,
  relative,
  seconds,
  className,
}: {
  value: string | null | undefined;
  relative?: boolean;
  seconds?: boolean;
  className?: string;
}) {
  if (!value) return <span className={cn("text-muted-foreground", className)}>—</span>;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <time dateTime={value} tabIndex={0} className={cn("whitespace-nowrap", className)}>
          {relative ? formatRelative(value) : formatLocal(value, { seconds })}
        </time>
      </TooltipTrigger>
      <TooltipContent>
        {formatUtc(value)} UTC{relative ? ` · ${formatLocal(value, { seconds: true })} local` : ""}
      </TooltipContent>
    </Tooltip>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      size="sm"
      variant="outline"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          setCopied(false);
        }
      }}
      aria-label={copied ? "Copied" : label}
    >
      {copied ? <Check /> : <Copy />}
      {copied ? "Copied" : label}
    </Button>
  );
}

export function CodeBlock({ code, label }: { code: string; label?: string }) {
  return (
    <div className="relative rounded-lg border bg-muted/50">
      <div className="absolute right-2 top-2">
        <CopyButton text={code} label={label ?? "Copy"} />
      </div>
      <pre className="overflow-x-auto p-3 pr-28 font-mono text-xs leading-5">
        <code>{code}</code>
      </pre>
    </div>
  );
}

export function Mono({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn("font-mono text-xs", className)}>{children}</span>;
}
