"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { createContext, type ReactNode, useCallback, useContext, useMemo } from "react";
import useSWR, { type SWRConfiguration } from "swr";
import {
  type ApiError,
  type Insights,
  endpoints,
  type Environment,
  type Me,
  type OrgSummary,
  type Project,
  TIME_RANGES,
  type TimeRange,
  swrFetcher,
} from "./api";

/** Typed SWR wrapper. Pass null to skip. */
export function useApi<T>(url: string | null, config?: SWRConfiguration<T, ApiError>) {
  return useSWR<T, ApiError>(url, swrFetcher, { revalidateOnFocus: false, shouldRetryOnError: false, ...config });
}

export const SCOPE_KEYS = ["project", "env", "range"] as const;

export interface Scope {
  me: Me;
  orgs: OrgSummary[];
  projects: Project[];
  project: Project;
  org: OrgSummary | undefined;
  /** null = all environments */
  envId: string | null;
  env: Environment | null;
  range: TimeRange;
  /** owner/admin on the project's organization */
  canEdit: boolean;
  isOwner: boolean;
  /** Build an in-app href that keeps project/env/range in the query. */
  href: (path: string, extra?: Record<string, string | null | undefined>) => string;
  setScope: (patch: Partial<Record<(typeof SCOPE_KEYS)[number], string | null>>) => void;
  refreshProjects: () => Promise<unknown>;
}

const ScopeContext = createContext<Scope | null>(null);

export function useScope(): Scope {
  const v = useContext(ScopeContext);
  if (!v) throw new Error("useScope must be used inside the dashboard shell");
  return v;
}

export function parseRange(v: string | null): TimeRange {
  return TIME_RANGES.includes(v as TimeRange) ? (v as TimeRange) : "24h";
}

export function ScopeProvider({
  me,
  projects,
  project,
  refreshProjects,
  children,
}: {
  me: Me;
  projects: Project[];
  project: Project;
  refreshProjects: () => Promise<unknown>;
  children: ReactNode;
}) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const envParam = params.get("env");
  const env = project.environments.find((e) => e.id === envParam) ?? null;
  const range = parseRange(params.get("range"));

  const baseQuery = useCallback(() => {
    const q = new URLSearchParams();
    q.set("project", project.id);
    if (env) q.set("env", env.id);
    if (range !== "24h") q.set("range", range);
    return q;
  }, [project.id, env, range]);

  const href = useCallback(
    (path: string, extra?: Record<string, string | null | undefined>) => {
      const q = baseQuery();
      for (const [k, v] of Object.entries(extra ?? {})) {
        if (v) q.set(k, v);
        else q.delete(k);
      }
      return `${path}?${q.toString()}`;
    },
    [baseQuery],
  );

  const setScope = useCallback<Scope["setScope"]>(
    (patch) => {
      const q = new URLSearchParams(params.toString());
      for (const [k, v] of Object.entries(patch)) {
        if (v) q.set(k, v);
        else q.delete(k);
      }
      // switching project invalidates the environment selection and any detail page
      let path = pathname;
      if (patch.project && patch.project !== project.id) {
        q.delete("env");
        if (/^\/(agents|traces)\/.+/.test(pathname)) path = `/${pathname.split("/")[1]}`;
      }
      router.push(`${path}?${q.toString()}`);
    },
    [params, pathname, project.id, router],
  );

  const value = useMemo<Scope>(() => {
    const org = me.organizations.find((o) => o.id === project.organization_id);
    const role = project.role ?? org?.role;
    return {
      me,
      orgs: me.organizations,
      projects,
      project,
      org,
      envId: env?.id ?? null,
      env,
      range,
      canEdit: role === "owner" || role === "admin",
      isOwner: role === "owner",
      href,
      setScope,
      refreshProjects,
    };
  }, [me, projects, project, env, range, href, setScope, refreshProjects]);

  return <ScopeContext.Provider value={value}>{children}</ScopeContext.Provider>;
}

/** Ranked findings for the current scope. Shared SWR key, so the shell and pages share one request. */
export function useInsights() {
  const { project, range, envId } = useScope();
  return useApi<Insights>(endpoints.insights(project.id, { range, environment_id: envId }), {
    refreshInterval: 60_000,
    keepPreviousData: true,
  });
}

/** Current scope as query values (for merging into finding hrefs). */
export function useScopeQuery() {
  const { project, envId, range } = useScope();
  return { project: project.id, env: envId, range: range === "24h" ? null : range };
}
