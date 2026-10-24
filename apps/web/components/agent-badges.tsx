import { Ban, Eye, ShieldQuestion } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { StatusBadge } from "@/components/status";

export function IdentityBadges() {
  return (
    <>
      <Badge variant="outline" title="Identity reported by the instrumented SDK installation">
        <Eye aria-hidden /> Observed via SDK
      </Badge>
      <Badge
        variant="outline"
        title="agent_uid is a registered, instrumented identity — not a cryptographically authenticated principal"
      >
        <ShieldQuestion aria-hidden /> Not cryptographically verified
      </Badge>
    </>
  );
}

export function AgentStatusBadge({ status }: { status: string }) {
  if (status === "blocked")
    return (
      <Badge variant="destructive">
        <Ban aria-hidden /> Blocked
      </Badge>
    );
  if (status === "unregistered") return <StatusBadge status="warning" label="Unregistered" />;
  return <Badge variant="secondary">{status === "observed" ? "Active" : status}</Badge>;
}

export function RelationBadge({ type }: { type: string }) {
  if (type === "runtime_handoff") return <StatusBadge status="info" label="Observed handoff" />;
  if (type === "configured_sub_agent") return <Badge variant="outline">Configured sub-agent</Badge>;
  return <Badge variant="outline">{type}</Badge>;
}

/** Policy outcome in plain words. Observe-mode denials are explicitly "not blocked". */
export function DecisionBadge({ decision, enforced }: { decision: string | null; enforced?: boolean }) {
  if (decision === "WOULD_DENY" || (decision === "DENY" && enforced === false)) {
    return <StatusBadge status="warning" label="Would block — NOT blocked (observe mode)" />;
  }
  if (decision === "DENY") return <StatusBadge status="critical" label="Blocked" />;
  if (decision === "ALLOW") return <StatusBadge status="healthy" label="Allowed" />;
  return <span className="text-muted-foreground">—</span>;
}
