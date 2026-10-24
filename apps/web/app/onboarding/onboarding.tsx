"use client";

import { Activity, CheckCircle2, Circle, Loader2, LogOut } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { type FormEvent, type ReactNode, useState } from "react";
import useSWR from "swr";
import { CodeBlock, ErrorNotice, Timestamp } from "@/components/common";
import { KeyReveal, sdkSnippet } from "@/components/key-reveal";
import { logout } from "@/components/shell/session";
import { SimpleSelect } from "@/components/simple-select";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  type CreatedApiKey,
  type Me,
  type OrgSummary,
  type Onboarding as OnboardingStatus,
  type Project,
  api,
  endpoints,
  paths,
  swrFetcher,
} from "@/lib/api";
import { useApi } from "@/lib/scope";
import { cn } from "@/lib/utils";

const ENV_CHOICES = ["dev", "staging", "production"];

export function Onboarding({ sdkApiUrl }: { sdkApiUrl: string }) {
  const params = useSearchParams();
  const me = useApi<Me>(endpoints.me());
  const editableOrgs = (me.data?.organizations ?? []).filter((o) => o.role !== "viewer");

  const [orgId, setOrgId] = useState<string | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [envId, setEnvId] = useState<string>("");
  const [key, setKey] = useState<CreatedApiKey | null>(null);

  // Resume for an existing project (?project=<id>), e.g. from Settings → SDK setup guide.
  const resumeId = params.get("project");
  const resume = useApi<Project>(resumeId && !project ? endpoints.project(resumeId) : null);
  if (resume.data && !project) {
    setProject(resume.data);
    setOrgId(resume.data.organization_id);
    setEnvId(resume.data.environments[0]?.id ?? "");
  }

  const effectiveOrg = orgId ?? (editableOrgs.length === 1 ? editableOrgs[0].id : null);

  if (me.error) {
    return (
      <Layout>
        <ErrorNotice error={me.error} title="Couldn't load your account" onRetry={() => void me.mutate()} />
      </Layout>
    );
  }
  if (!me.data || (resumeId && !project && !resume.error)) {
    return (
      <Layout>
        <Skeleton className="h-40" />
      </Layout>
    );
  }

  const onlyViewer = me.data.organizations.length > 0 && editableOrgs.length === 0;

  return (
    <Layout>
      <div className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight">Connect your first agent</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Five steps, about five minutes. Only metadata is collected by default: prompts and replies are never stored.
        </p>
      </div>

      {onlyViewer && !project && (
        <p className="mb-4 rounded-lg border bg-muted/50 px-4 py-3 text-sm text-muted-foreground">
          You can view your organization but not create projects. Ask an admin, or create your own organization below.{" "}
          <Link className="underline underline-offset-4" href="/overview">
            Go to the dashboard
          </Link>
        </p>
      )}
      {resume.error ? <ErrorNotice error={resume.error} title="Couldn't load that project" /> : null}

      <ol className="space-y-3">
        <Step n={1} title="Organization" done={!!effectiveOrg} active={!effectiveOrg}>
          {effectiveOrg ? (
            <p className="text-sm">
              {me.data.organizations.find((o) => o.id === effectiveOrg)?.name ?? "Organization"}{" "}
              {!project && editableOrgs.length > 1 && (
                <Button size="sm" variant="link" onClick={() => setOrgId(null)}>
                  Change
                </Button>
              )}
            </p>
          ) : (
            <OrgStep
              orgs={editableOrgs}
              onDone={async (id) => {
                await me.mutate();
                setOrgId(id);
              }}
            />
          )}
        </Step>

        <Step n={2} title="Project & environments" done={!!project} active={!!effectiveOrg && !project}>
          {project ? (
            <p className="text-sm">
              {project.name} <span className="text-muted-foreground">({project.environments.map((e) => e.name).join(", ")})</span>
            </p>
          ) : effectiveOrg ? (
            <ProjectStep
              orgId={effectiveOrg}
              onDone={(p) => {
                setProject(p);
                setEnvId(p.environments[0]?.id ?? "");
              }}
            />
          ) : null}
        </Step>

        <Step n={3} title="Create an SDK key" done={!!key} active={!!project && !key}>
          {project && !key && <KeyStep project={project} envId={envId} setEnvId={setEnvId} onDone={setKey} />}
          {key && <KeyReveal apiKey={key} />}
        </Step>

        <Step n={4} title="Add the plugin to your app" done={false} active={!!project}>
          {project && (
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">
                Install <code className="font-mono">agentcontrol-adk</code> and register the plugin on your ADK <code className="font-mono">App</code>:
              </p>
              <CodeBlock code={sdkSnippet(key?.api_key, sdkApiUrl)} label="Copy snippet" />
            </div>
          )}
        </Step>

        <Step n={5} title="Run it once" done={false} active={!!project}>
          {project && <FirstEvent project={project} />}
        </Step>
      </ol>
    </Layout>
  );
}

function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen">
      <header className="flex h-14 items-center justify-between border-b bg-background px-4 sm:px-6">
        <Link href="/overview" className="flex items-center gap-2 font-semibold">
          <Activity className="size-5" aria-hidden />
          AgentControl
        </Link>
        <Button variant="ghost" size="sm" onClick={() => void logout()}>
          <LogOut /> Sign out
        </Button>
      </header>
      <main className="mx-auto max-w-3xl px-4 py-8 sm:px-6">{children}</main>
    </div>
  );
}

function Step({ n, title, done, active, children }: { n: number; title: string; done: boolean; active: boolean; children?: ReactNode }) {
  return (
    <li className={cn("rounded-xl bg-card p-4 ring-1", active ? "ring-foreground/25" : "ring-foreground/10")}>
      <div className="mb-2 flex items-center gap-2">
        {done ? (
          <CheckCircle2 className="size-5 text-healthy" aria-label="Done" />
        ) : (
          <Circle className={cn("size-5", active ? "text-foreground" : "text-muted-foreground/50")} aria-hidden />
        )}
        <h2 className={cn("text-sm font-semibold", !active && !done && "text-muted-foreground")}>
          {n}. {title}
        </h2>
      </div>
      {(active || done) && <div className="pl-7">{children}</div>}
    </li>
  );
}

function OrgStep({ orgs, onDone }: { orgs: OrgSummary[]; onDone: (id: string) => Promise<void> }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [pick, setPick] = useState(orgs[0]?.id ?? "");

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const org = await api.post<OrgSummary>(paths.orgs(), { name: name.trim() });
      await onDone(org.id);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      {orgs.length > 0 && (
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-56 flex-1 space-y-1.5">
            <Label htmlFor="org-pick">Use an existing organization</Label>
            <SimpleSelect id="org-pick" className="w-full" value={pick} onChange={setPick} options={orgs.map((o) => ({ value: o.id, label: `${o.name} (${o.role})` }))} />
          </div>
          <Button variant="outline" onClick={() => void onDone(pick)} disabled={!pick}>
            Continue
          </Button>
        </div>
      )}
      <form onSubmit={create} className="flex flex-wrap items-end gap-2">
        <div className="min-w-56 flex-1 space-y-1.5">
          <Label htmlFor="org-name">{orgs.length ? "…or create a new organization" : "Organization name"}</Label>
          <Input id="org-name" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} placeholder="Acme Inc." />
        </div>
        <Button type="submit" disabled={!name.trim() || busy}>
          {busy ? "Creating…" : "Create organization"}
        </Button>
      </form>
      {error ? <ErrorNotice error={error} title="Organization not created" /> : null}
    </div>
  );
}

function ProjectStep({ orgId, onDone }: { orgId: string; onDone: (p: Project) => void }) {
  const existing = useSWR(endpoints.orgProjects(orgId), swrFetcher<Project[]>);
  const [name, setName] = useState("");
  const [envs, setEnvs] = useState<string[]>(["dev"]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onDone(await api.post<Project>(paths.orgProjects(orgId), { name: name.trim(), environments: envs }));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      {existing.data && existing.data.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-sm font-medium">Use an existing project</p>
          <div className="flex flex-wrap gap-2">
            {existing.data.map((p) => (
              <Button key={p.id} size="sm" variant="outline" onClick={() => onDone(p)}>
                {p.name}
              </Button>
            ))}
          </div>
        </div>
      )}
      <form onSubmit={create} className="space-y-3">
        <div className="space-y-1.5">
          <Label htmlFor="project-name">Project name</Label>
          <Input id="project-name" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} placeholder="support-bot" />
        </div>
        <fieldset className="space-y-1.5">
          <legend className="text-sm font-medium">Environments</legend>
          <div className="flex flex-wrap gap-4">
            {ENV_CHOICES.map((env) => (
              <div key={env} className="flex items-center gap-1.5">
                <Checkbox
                  id={`env-${env}`}
                  checked={envs.includes(env)}
                  onCheckedChange={(v) => setEnvs((cur) => (v ? [...new Set([...cur, env])] : cur.filter((x) => x !== env)))}
                />
                <Label htmlFor={`env-${env}`} className="font-normal">
                  {env}
                </Label>
              </div>
            ))}
          </div>
        </fieldset>
        {error ? <ErrorNotice error={error} title="Project not created" /> : null}
        <Button type="submit" disabled={!name.trim() || envs.length === 0 || busy}>
          {busy ? "Creating…" : "Create project"}
        </Button>
      </form>
    </div>
  );
}

function KeyStep({
  project,
  envId,
  setEnvId,
  onDone,
}: {
  project: Project;
  envId: string;
  setEnvId: (v: string) => void;
  onDone: (k: CreatedApiKey) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (project.role === "viewer") return <p className="text-sm text-muted-foreground">Only admins and owners can create SDK keys.</p>;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-48 space-y-1.5">
          <Label htmlFor="key-env">Environment</Label>
          <SimpleSelect
            id="key-env"
            className="w-full"
            value={envId}
            onChange={setEnvId}
            options={project.environments.map((e) => ({ value: e.id, label: `${e.name} (${e.enforcement_mode})` }))}
          />
        </div>
        <Button
          disabled={!envId || busy}
          onClick={async () => {
            setBusy(true);
            setError(null);
            try {
              const env = project.environments.find((e) => e.id === envId);
              onDone(await api.post<CreatedApiKey>(paths.keys(project.id), { environment_id: envId, name: `${env?.name ?? "sdk"} key` }));
            } catch (err) {
              setError(err);
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? "Creating…" : "Generate key"}
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">Each key works for one project and one environment.</p>
      {error ? <ErrorNotice error={error} title="Key not created" /> : null}
    </div>
  );
}

function FirstEvent({ project }: { project: Project }) {
  const status = useApi<OnboardingStatus>(endpoints.onboarding(project.id), {
    refreshInterval: (d) => (d?.last_event_at ? 0 : 3000),
  });
  if (status.error) return <ErrorNotice error={status.error} />;
  const connected = !!status.data?.last_event_at;
  return (
    <div className="space-y-3" aria-live="polite">
      {connected ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <StatusBadge status="healthy" label="Connected" />
          <span className="text-muted-foreground">
            Last event <Timestamp value={status.data?.last_event_at} relative /> · {(status.data?.agents ?? 0).toLocaleString()} agent(s) found
          </span>
        </div>
      ) : (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Waiting for first event… run your agent once.
        </p>
      )}
      <Button asChild variant={connected ? "default" : "outline"}>
        <Link href={`/overview?project=${project.id}`}>{connected ? "Open dashboard" : "Skip to dashboard"}</Link>
      </Button>
    </div>
  );
}
