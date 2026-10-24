"use client";

import { Info, KeyRound, Plus, Trash2, UserPlus } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";
import { ErrorNotice, PageHeader, ReadOnlyHint, TableSkeleton, Timestamp } from "@/components/common";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { KeyReveal } from "@/components/key-reveal";
import { SimpleSelect } from "@/components/simple-select";
import { StatusBadge } from "@/components/status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type ApiKey, type CreatedApiKey, type EnforcementMode, type Member, type Role, api, endpoints, paths } from "@/lib/api";
import { useApi, useScope } from "@/lib/scope";
import { cn } from "@/lib/utils";

export default function SettingsPage() {
  const { project, org, canEdit } = useScope();
  useEffect(() => {
    const t = setTimeout(() => {
      if (window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
    }, 300);
    return () => clearTimeout(t);
  }, []);
  return (
    <>
      <PageHeader
        title="Settings"
        description={`SDK keys, environments and team access for ${org?.name ?? "your organization"} / ${project.name}.`}
        actions={
          <Button asChild variant="outline">
            <Link href={`/onboarding?project=${project.id}`}>
              <KeyRound /> SDK setup guide
            </Link>
          </Button>
        }
      />
      {!canEdit && (
        <div className="mb-4">
          <ReadOnlyHint />
        </div>
      )}
      <div className="space-y-4">
        <Keys />
        <div className="grid gap-4 lg:grid-cols-2">
          <Environments />
          <Retention />
        </div>
        <Members />
      </div>
    </>
  );
}

// ------------------------------------------------------------------ keys --------------
function keyStatus(k: ApiKey): { status: "critical" | "warning" | "healthy" | "info"; label: string } {
  if (k.status !== "active") return { status: "info", label: k.status === "revoked" ? "Revoked" : k.status };
  if (k.expires_at && Date.parse(k.expires_at) < Date.now()) return { status: "critical", label: "Expired" };
  if (k.expires_at && Date.parse(k.expires_at) - Date.now() < 14 * 86_400_000) return { status: "warning", label: "Expires soon" };
  if (!k.last_used_at) return { status: "info", label: "Never used" };
  return { status: "healthy", label: "Active" };
}

function Keys() {
  const { project, canEdit } = useScope();
  const keys = useApi<ApiKey[]>(endpoints.keys(project.id));
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<ApiKey | null>(null);

  return (
    <Card id="keys" className="scroll-mt-20">
      <CardHeader>
        <CardTitle>SDK keys</CardTitle>
        <CardDescription>Each key belongs to one environment. Only a hash is stored; the full key is shown once.</CardDescription>
        <CardAction>
          <Button disabled={!canEdit} onClick={() => setCreating(true)}>
            <Plus /> Create key
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="px-0">
        {keys.error ? (
          <div className="px-4">
            <ErrorNotice error={keys.error} onRetry={() => void keys.mutate()} />
          </div>
        ) : !keys.data ? (
          <TableSkeleton rows={3} />
        ) : keys.data.length === 0 ? (
          <p className="px-4 text-sm text-muted-foreground">No keys yet. Create one to connect your first agent.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Status</TableHead>
                <TableHead>Name</TableHead>
                <TableHead>Prefix</TableHead>
                <TableHead>Environment</TableHead>
                <TableHead>Scopes</TableHead>
                <TableHead>Created</TableHead>
                <TableHead>Last used</TableHead>
                <TableHead>Expires</TableHead>
                <TableHead className="pr-4">
                  <span className="sr-only">Actions</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {keys.data.map((k) => {
                const s = keyStatus(k);
                return (
                  <TableRow key={k.id} className={cn(k.status !== "active" && "text-muted-foreground")}>
                    <TableCell className="pl-4">
                      <StatusBadge status={s.status} label={s.label} />
                    </TableCell>
                    <TableCell>{k.name}</TableCell>
                    <TableCell className="font-mono text-xs">{k.key_prefix}</TableCell>
                    <TableCell>{k.environment ?? "—"}</TableCell>
                    <TableCell>
                      <span className="inline-flex flex-wrap gap-1">
                        {k.scopes.map((x) => (
                          <Badge key={x} variant="outline">
                            {x}
                          </Badge>
                        ))}
                      </span>
                    </TableCell>
                    <TableCell>
                      <Timestamp value={k.created_at} relative />
                    </TableCell>
                    <TableCell>
                      <Timestamp value={k.last_used_at} relative />
                    </TableCell>
                    <TableCell>{k.expires_at ? <Timestamp value={k.expires_at} /> : <span className="text-muted-foreground">Never</span>}</TableCell>
                    <TableCell className="pr-4 text-right">
                      {k.status === "active" && (
                        <Button size="sm" variant="ghost" disabled={!canEdit} onClick={() => setRevoking(k)}>
                          Revoke
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}
      </CardContent>
      {creating && <CreateKeyDialog onClose={() => setCreating(false)} onCreated={() => void keys.mutate()} />}
      <ConfirmDialog
        open={!!revoking}
        onClose={() => setRevoking(null)}
        title="Revoke this key?"
        confirmLabel="Revoke key"
        successMessage="Key revoked"
        onConfirm={async () => {
          if (!revoking) return;
          await api.post(paths.revokeKey(project.id, revoking.id));
          await keys.mutate();
        }}
      >
        {revoking && (
          <p>
            Apps using <code className="font-mono">{revoking.key_prefix}</code> ({revoking.environment}) will stop reporting and protected tools will be
            blocked within seconds. Further use is flagged as a security alert. This can&apos;t be undone.
          </p>
        )}
      </ConfirmDialog>
    </Card>
  );
}

function CreateKeyDialog({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const { project } = useScope();
  const [name, setName] = useState("sdk key");
  const [envId, setEnvId] = useState(project.environments[0]?.id ?? "");
  const [expires, setExpires] = useState("");
  const [scopes, setScopes] = useState<string[]>(["ingest", "policy:evaluate"]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [created, setCreated] = useState<CreatedApiKey | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const k = await api.post<CreatedApiKey>(paths.keys(project.id), {
        name: name.trim() || "sdk key",
        environment_id: envId,
        scopes,
        expires_in_days: expires ? Number(expires) : null,
      });
      setCreated(k);
      onCreated();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{created ? "Key created" : "Create SDK key"}</DialogTitle>
          <DialogDescription>{created ? "Store it somewhere safe before closing." : "Keys never grant dashboard access or rule changes."}</DialogDescription>
        </DialogHeader>
        {created ? (
          <KeyReveal apiKey={created} />
        ) : (
          <form id="key-form" onSubmit={submit} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="key-name">Name</Label>
              <Input id="key-name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="key-env">Environment</Label>
              <SimpleSelect id="key-env" className="w-full" value={envId} onChange={setEnvId} options={project.environments.map((e) => ({ value: e.id, label: e.name }))} />
            </div>
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Permissions</legend>
              {(
                [
                  ["ingest", "Send telemetry (ingest)"],
                  ["policy:evaluate", "Ask for policy decisions (policy:evaluate)"],
                ] as const
              ).map(([s, label]) => (
                <div key={s} className="flex items-center gap-2">
                  <Checkbox
                    id={`scope-${s}`}
                    checked={scopes.includes(s)}
                    onCheckedChange={(v) => setScopes((cur) => (v ? [...new Set([...cur, s])] : cur.filter((x) => x !== s)))}
                  />
                  <Label htmlFor={`scope-${s}`} className="font-normal">
                    {label}
                  </Label>
                </div>
              ))}
            </fieldset>
            <div className="space-y-1.5">
              <Label htmlFor="key-exp">Expires in days (optional)</Label>
              <Input id="key-exp" type="number" min={1} max={730} value={expires} onChange={(e) => setExpires(e.target.value)} placeholder="Never" />
            </div>
            {error ? <ErrorNotice error={error} title="Key not created" /> : null}
          </form>
        )}
        <DialogFooter>
          {created ? (
            <Button onClick={onClose}>I&apos;ve stored the key</Button>
          ) : (
            <>
              <Button variant="outline" onClick={onClose}>
                Cancel
              </Button>
              <Button type="submit" form="key-form" disabled={!envId || scopes.length === 0 || busy}>
                {busy ? "Creating…" : "Create key"}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ------------------------------------------------------------------ environments ------
function Environments() {
  const { project, canEdit, refreshProjects } = useScope();
  const [name, setName] = useState("");
  const [mode, setMode] = useState<EnforcementMode>("enforce");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const valid = /^[a-z0-9][a-z0-9_-]*$/.test(name) && name.length <= 40;

  async function add(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post(paths.environments(project.id), { name, enforcement_mode: mode });
      toast.success(`Environment ${name} added`);
      setName("");
      await refreshProjects();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Environments</CardTitle>
        <CardDescription>Separate dev, staging and production data. Change enforcement on the Policies page.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <ul className="divide-y">
          {project.environments.map((e) => (
            <li key={e.id} className="flex items-center justify-between py-2 text-sm first:pt-0">
              <span className="font-medium">{e.name}</span>
              {e.enforcement_mode === "enforce" ? <StatusBadge status="healthy" label="Enforcing" /> : <StatusBadge status="warning" label="Observe only" />}
            </li>
          ))}
        </ul>
        {canEdit && (
          <form onSubmit={add} className="flex flex-wrap items-end gap-2">
            <div className="min-w-36 flex-1 space-y-1.5">
              <Label htmlFor="env-name">New environment</Label>
              <Input
                id="env-name"
                value={name}
                maxLength={40}
                onChange={(e) => setName(e.target.value.toLowerCase())}
                placeholder="staging"
                aria-invalid={!!name && !valid}
                aria-describedby="env-name-hint"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="env-mode">Mode</Label>
              <SimpleSelect
                id="env-mode"
                value={mode}
                onChange={(v) => setMode(v as EnforcementMode)}
                options={[
                  { value: "enforce", label: "Enforce" },
                  { value: "observe", label: "Observe" },
                ]}
              />
            </div>
            <Button type="submit" variant="outline" disabled={!valid || busy}>
              <Plus /> Add
            </Button>
            <p id="env-name-hint" className="w-full text-xs text-muted-foreground">
              Lowercase letters, digits, - and _.
            </p>
          </form>
        )}
        {error ? <ErrorNotice error={error} title="Environment not added" /> : null}
      </CardContent>
    </Card>
  );
}

// ------------------------------------------------------------------ retention ---------
function Retention() {
  const { project } = useScope();
  return (
    <Card>
      <CardHeader>
        <CardTitle>Data collection &amp; retention</CardTitle>
        <CardDescription>What the SDK sends and how long it is kept.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <p className="flex gap-2">
          <Info className="mt-0.5 size-4 shrink-0 text-info" aria-hidden />
          <span>
            <strong>Metadata only by default.</strong> Event types, agent and tool names, policy outcomes, durations and token counts. No prompts,
            model replies or tool arguments.
          </span>
        </p>
        <p className="flex items-center gap-2">
          Content capture for this project:
          {project.allow_content_capture ? <StatusBadge status="warning" label="Allowed" /> : <StatusBadge status="healthy" label="Off" />}
        </p>
        <p className="text-muted-foreground">
          Analytics are kept <strong>30 days in dev</strong> and <strong>90 days in staging</strong> by default; production follows your contract. The
          dashboard looks back at most 30 days.
        </p>
        <p className="text-muted-foreground">Policy decisions, security alerts and change history live in the control-plane database.</p>
      </CardContent>
    </Card>
  );
}

// ------------------------------------------------------------------ members -----------
function Members() {
  const { project, canEdit, isOwner, me } = useScope();
  const orgId = project.organization_id;
  const members = useApi<Member[]>(endpoints.members(orgId));
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [removing, setRemoving] = useState<Member | null>(null);
  const [rowError, setRowError] = useState<unknown>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post(paths.members(orgId), { email: email.trim(), role });
      toast.success(`${email.trim()} added as ${role}`);
      setEmail("");
      await members.mutate();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const roleOptions = [
    { value: "viewer", label: "Viewer" },
    { value: "admin", label: "Admin" },
    { value: "owner", label: "Owner", disabled: !isOwner },
  ];

  return (
    <Card>
      <CardHeader>
        <CardTitle>Team</CardTitle>
        <CardDescription>Viewers can look; admins manage projects, keys and rules; owners also manage roles.</CardDescription>
      </CardHeader>
      <CardContent className="px-0">
        {members.error ? (
          <div className="px-4">
            <ErrorNotice error={members.error} onRetry={() => void members.mutate()} />
          </div>
        ) : !members.data ? (
          <TableSkeleton rows={3} />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Email</TableHead>
                <TableHead>Role</TableHead>
                <TableHead>Added</TableHead>
                <TableHead className="pr-4">
                  <span className="sr-only">Actions</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {members.data.map((m) => (
                <TableRow key={m.user_id}>
                  <TableCell className="pl-4">
                    {m.email} {m.user_id === me.user.id && <span className="text-xs text-muted-foreground">(you)</span>}
                    {m.pending && (
                      <Badge variant="outline" className="ml-1">
                        Hasn&apos;t signed in yet
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    {isOwner ? (
                      <SimpleSelect
                        aria-label={`Role for ${m.email}`}
                        size="sm"
                        className="w-28"
                        value={m.role}
                        onChange={async (v) => {
                          setRowError(null);
                          try {
                            await api.patch(paths.member(orgId, m.user_id), { role: v });
                            toast.success(`${m.email} is now ${v}`);
                            await members.mutate();
                          } catch (err) {
                            setRowError(err);
                          }
                        }}
                        options={roleOptions}
                      />
                    ) : (
                      <Badge variant="secondary">{m.role}</Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    <Timestamp value={m.added_at} relative />
                  </TableCell>
                  <TableCell className="pr-4 text-right">
                    {canEdit && (m.role !== "owner" || isOwner) && (
                      <Button size="icon-sm" variant="ghost" onClick={() => setRemoving(m)} aria-label={`Remove ${m.email}`}>
                        <Trash2 className="text-destructive" />
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {rowError ? (
          <div className="px-4 pt-3">
            <ErrorNotice error={rowError} title="Role not changed" />
          </div>
        ) : null}
        {canEdit && (
          <form onSubmit={add} className="mt-2 flex flex-wrap items-end gap-2 border-t px-4 pt-4">
            <div className="min-w-56 flex-1 space-y-1.5">
              <Label htmlFor="member-email">Add someone by email</Label>
              <Input id="member-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="teammate@company.com" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="member-role">Role</Label>
              <SimpleSelect id="member-role" className="w-32" value={role} onChange={(v) => setRole(v as Role)} options={roleOptions} />
            </div>
            <Button type="submit" disabled={!email.trim() || busy}>
              <UserPlus /> Add
            </Button>
            {error ? (
              <div className="w-full">
                <ErrorNotice error={error} title="Member not added" />
              </div>
            ) : null}
          </form>
        )}
      </CardContent>
      <ConfirmDialog
        open={!!removing}
        onClose={() => setRemoving(null)}
        title="Remove member?"
        confirmLabel="Remove"
        successMessage="Member removed"
        onConfirm={async () => {
          if (!removing) return;
          await api.del(paths.member(orgId, removing.user_id));
          await members.mutate();
        }}
      >
        {removing && (
          <p>
            <strong>{removing.email}</strong> will lose access to every project in this organization.
          </p>
        )}
      </ConfirmDialog>
    </Card>
  );
}
