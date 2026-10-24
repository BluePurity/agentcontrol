"use client";

import { type FormEvent, useId, useMemo, useState } from "react";
import { toast } from "sonner";
import { ErrorNotice } from "@/components/common";
import { SimpleSelect } from "@/components/simple-select";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { type AgentListItem, type Policy, type PolicyInput, type ToolListItem, api, paths } from "@/lib/api";
import { useScope } from "@/lib/scope";

const ACTION_RE = /^[A-Za-z0-9_.\-:/]+$/;

function Field({ label, htmlFor, hint, children }: { label: string; htmlFor: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function PolicyForm({
  policy,
  agents,
  tools,
  onClose,
  onSaved,
}: {
  policy: Policy | null;
  agents: AgentListItem[];
  tools: ToolListItem[];
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const { project } = useScope();
  const listId = useId();
  const [form, setForm] = useState<PolicyInput>({
    environment_id: policy?.environment_id ?? null,
    agent_id: policy?.agent_id ?? null,
    tool_key: policy?.tool_key ?? null,
    action: policy?.action ?? "",
    resource_pattern: policy?.resource_pattern ?? null,
    effect: policy?.effect ?? "allow",
    enabled: policy?.enabled ?? true,
    priority: policy?.priority ?? 100,
    description: policy?.description ?? null,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const actions = useMemo(() => [...new Set([...tools.filter((t) => t.protected), ...tools].map((t) => t.action))], [tools]);
  const set = <K extends keyof PolicyInput>(k: K, v: PolicyInput[K]) => setForm((f) => ({ ...f, [k]: v }));
  const actionValid = ACTION_RE.test(form.action);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!actionValid) return;
    setBusy(true);
    setError(null);
    const body: PolicyInput = {
      ...form,
      resource_pattern: form.resource_pattern?.trim() || null,
      description: form.description?.trim() || null,
    };
    try {
      if (policy) await api.patch(paths.policy(project.id, policy.id), { ...body, expected_version: policy.version });
      else await api.post(paths.policies(project.id), body);
      toast.success(policy ? "Rule updated" : "Rule created");
      await onSaved();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{policy ? `Edit rule (v${policy.version})` : "New rule"}</DialogTitle>
          <DialogDescription>Every change is versioned with who made it and when.</DialogDescription>
        </DialogHeader>
        <form id="policy-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
          <Field label="Effect" htmlFor="pf-effect">
            <SimpleSelect
              id="pf-effect"
              className="w-full"
              value={form.effect}
              onChange={(v) => set("effect", v as "allow" | "deny")}
              options={[
                { value: "allow", label: "Allow" },
                { value: "deny", label: "Deny (always wins)" },
              ]}
            />
          </Field>
          <Field label="Agent" htmlFor="pf-agent">
            <SimpleSelect
              id="pf-agent"
              className="w-full"
              value={form.agent_id ?? ""}
              onChange={(v) => set("agent_id", v || null)}
              emptyLabel="Any agent"
              options={agents.map((a) => ({ value: a.id, label: `${a.display_name || a.agent_path} (${a.agent_path})` }))}
            />
          </Field>
          <Field
            label="Action"
            htmlFor="pf-action"
            hint={actionValid || !form.action ? "Suggestions come from your tools' actions." : "Use letters, digits and _ . - : / only."}
          >
            <Input
              id="pf-action"
              required
              list={listId}
              maxLength={128}
              value={form.action}
              aria-invalid={!!form.action && !actionValid}
              onChange={(e) => set("action", e.target.value)}
              placeholder="payments.execute"
            />
            <datalist id={listId}>
              {actions.map((a) => (
                <option key={a} value={a} />
              ))}
            </datalist>
          </Field>
          <Field label="Tool (optional)" htmlFor="pf-tool">
            <SimpleSelect
              id="pf-tool"
              className="w-full"
              value={form.tool_key ?? ""}
              onChange={(v) => {
                set("tool_key", v || null);
                const t = tools.find((x) => x.tool_key === v);
                if (t && !form.action) set("action", t.action);
              }}
              emptyLabel="Any tool with this action"
              options={tools.map((t) => ({ value: t.tool_key, label: `${t.tool_key}${t.protected ? " (protected)" : ""}` }))}
            />
          </Field>
          <Field label="Resource pattern (optional)" htmlFor="pf-resource" hint="Simple glob with * and ?, matched against the tool's resource argument.">
            <Input id="pf-resource" maxLength={256} value={form.resource_pattern ?? ""} onChange={(e) => set("resource_pattern", e.target.value)} placeholder="acct-*" />
          </Field>
          <Field label="Environment" htmlFor="pf-env">
            <SimpleSelect
              id="pf-env"
              className="w-full"
              value={form.environment_id ?? ""}
              onChange={(v) => set("environment_id", v || null)}
              emptyLabel="All environments"
              options={project.environments.map((e) => ({ value: e.id, label: e.name }))}
            />
          </Field>
          <Field label="Priority" htmlFor="pf-priority" hint="0–10,000; lower runs first.">
            <Input
              id="pf-priority"
              type="number"
              min={0}
              max={10000}
              value={form.priority}
              onChange={(e) => set("priority", Math.max(0, Math.min(10000, Number(e.target.value) || 0)))}
            />
          </Field>
          <div className="flex items-end gap-2 pb-1.5">
            <Switch id="pf-enabled" checked={form.enabled} onCheckedChange={(v) => set("enabled", v)} />
            <Label htmlFor="pf-enabled">Rule enabled</Label>
          </div>
          <div className="sm:col-span-2">
            <Field label="Description (optional)" htmlFor="pf-desc">
              <Textarea id="pf-desc" rows={2} maxLength={500} value={form.description ?? ""} onChange={(e) => set("description", e.target.value)} />
            </Field>
          </div>
          {error ? (
            <div className="sm:col-span-2">
              <ErrorNotice error={error} title="Rule not saved" />
            </div>
          ) : null}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" form="policy-form" disabled={!actionValid || busy}>
            {busy ? "Saving…" : policy ? "Save changes" : "Create rule"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
