"use client";

import { AlertTriangle } from "lucide-react";
import { CopyButton } from "@/components/common";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import type { CreatedApiKey } from "@/lib/api";

/** One-time display of a freshly created SDK key. */
export function KeyReveal({ apiKey }: { apiKey: CreatedApiKey }) {
  return (
    <div className="space-y-3">
      <Alert className="border-warning-line bg-warning-soft text-warning-fg">
        <AlertTriangle aria-hidden />
        <AlertTitle>Copy this key now — you won&apos;t see it again</AlertTitle>
        <AlertDescription className="text-warning-fg/90">
          Only a hash is stored. Keep it in a secret manager, not in source control.
        </AlertDescription>
      </Alert>
      <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-muted/50 p-2">
        <code className="min-w-0 flex-1 break-all font-mono text-xs" aria-label="API key">
          {apiKey.api_key}
        </code>
        <CopyButton text={apiKey.api_key} label="Copy key" />
      </div>
      <p className="text-xs text-muted-foreground">
        Environment <strong>{apiKey.environment}</strong> · scopes {apiKey.scopes.join(", ")} · prefix{" "}
        <code className="font-mono">{apiKey.key_prefix}</code>
      </p>
    </div>
  );
}

export function sdkSnippet(apiKey: string | undefined, sdkApiUrl: string): string {
  return `from agentcontrol_adk import AgentControlPlugin
app = App(name="my_app", root_agent=root_agent, plugins=[AgentControlPlugin()])
# env: AGENTCONTROL_API_KEY=${apiKey ?? "<key>"}  AGENTCONTROL_API_URL=${sdkApiUrl}`;
}
