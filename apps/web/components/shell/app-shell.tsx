"use client";

import {
  Activity,
  Bot,
  GitBranch,
  LayoutDashboard,
  LogOut,
  Menu,
  Monitor,
  Moon,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Sun,
  UserRound,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTheme } from "next-themes";
import { type ReactNode, useEffect, useState } from "react";
import useSWR from "swr";
import { ErrorNotice } from "@/components/common";
import { CountPill, StatusIcon } from "@/components/status";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { type Insights, type Me, type Project, TIME_RANGES, type TimeRange, endpoints, swrFetcher } from "@/lib/api";
import { ScopeProvider, useApi, useInsights, useScope } from "@/lib/scope";
import { navBadge, navCounts } from "@/lib/status";
import { cn } from "@/lib/utils";
import { FirebaseSessionSync, logout } from "./session";

const NAV = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/traces", label: "Traces", icon: GitBranch },
  { href: "/policies", label: "Policies", icon: ShieldCheck },
  { href: "/security", label: "Security", icon: ShieldAlert },
  { href: "/settings", label: "Settings", icon: Settings },
];

async function fetchAllProjects(key: readonly [string, ...string[]]): Promise<Project[]> {
  const lists = await Promise.all(key.slice(1).map((id) => swrFetcher<Project[]>(endpoints.orgProjects(id))));
  return lists.flat();
}

export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const params = useSearchParams();
  const me = useApi<Me>(endpoints.me());
  const orgIds = me.data?.organizations.map((o) => o.id) ?? [];
  const projects = useSWR(me.data ? (["projects", ...orgIds] as const) : null, fetchAllProjects, { revalidateOnFocus: false });
  const project = projects.data?.find((p) => p.id === params.get("project"));

  useEffect(() => {
    if (!me.data || !projects.data) return;
    if (projects.data.length === 0) {
      router.replace("/onboarding");
      return;
    }
    if (!project) {
      const q = new URLSearchParams(params.toString());
      q.set("project", projects.data[0].id);
      q.delete("env");
      router.replace(`${window.location.pathname}?${q.toString()}${window.location.hash}`);
    }
  }, [me.data, projects.data, project, params, router]);

  const error = me.error ?? projects.error;
  if (error) {
    return (
      <div className="mx-auto max-w-lg p-8">
        <ErrorNotice
          error={error}
          title="Couldn't load your workspace"
          onRetry={() => {
            void me.mutate();
            void projects.mutate();
          }}
        />
      </div>
    );
  }
  if (!me.data || !projects.data || !project) return <ShellSkeleton />;

  return (
    <ScopeProvider me={me.data} projects={projects.data} project={project} refreshProjects={() => projects.mutate()}>
      <FirebaseSessionSync />
      <Frame>{children}</Frame>
    </ScopeProvider>
  );
}

function Frame({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  const [lastPath, setLastPath] = useState(pathname);
  if (pathname !== lastPath) {
    setLastPath(pathname);
    setOpen(false);
  }

  return (
    <div className="flex min-h-screen">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r bg-sidebar text-sidebar-foreground lg:flex lg:flex-col">
        <SidebarBody />
      </aside>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="left" className="w-72 bg-sidebar p-0">
          <SheetHeader className="sr-only">
            <SheetTitle>Navigation</SheetTitle>
            <SheetDescription>Main navigation</SheetDescription>
          </SheetHeader>
          <SidebarBody />
        </SheetContent>
      </Sheet>
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onMenu={() => setOpen(true)} />
        <main id="main" className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
          {children}
        </main>
      </div>
    </div>
  );
}

function SidebarBody() {
  const pathname = usePathname();
  const { href } = useScope();
  const insights = useInsights();
  const counts = navCounts(insights.data?.findings);
  return (
    <nav aria-label="Main" className="flex h-full flex-col">
      <div className="flex h-14 items-center border-b px-4">
        <Link href={href("/overview")} className="flex items-center gap-2 font-semibold">
          <Activity className="size-5" aria-hidden />
          AgentControl
        </Link>
      </div>
      <ul className="flex-1 space-y-0.5 p-2">
        {NAV.map((item) => {
          const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
          const badge = navBadge(counts[item.href]);
          const Icon = item.icon;
          return (
            <li key={item.href}>
              <Link
                href={href(item.href)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors",
                  active
                    ? "bg-sidebar-accent font-medium text-sidebar-accent-foreground"
                    : "text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                )}
              >
                <Icon className="size-4" aria-hidden />
                {item.label}
                {badge && <CountPill count={badge.count} severity={badge.severity} />}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function ProjectDot({ projectId }: { projectId: string }) {
  const { range, envId, project } = useScope();
  // Current project shares the shell's insights request; others are fetched only while the menu is open.
  const insights = useApi<Insights>(
    endpoints.insights(projectId, { range, environment_id: projectId === project.id ? envId : null }),
  );
  if (!insights.data) return <span className="size-4" aria-hidden />;
  return <StatusIcon status={insights.data.status} className="size-3.5" />;
}

function TopBar({ onMenu }: { onMenu: () => void }) {
  const { projects, project, envId, range, setScope, orgs, me } = useScope();
  const { theme, setTheme } = useTheme();
  const orgName = (id: string) => orgs.find((o) => o.id === id)?.name ?? "";
  const byOrg = orgs
    .map((o) => ({ org: o, projects: projects.filter((p) => p.organization_id === o.id) }))
    .filter((g) => g.projects.length);

  return (
    <header className="sticky top-0 z-20 flex min-h-14 flex-wrap items-center gap-2 border-b bg-background/90 px-4 py-2 backdrop-blur sm:px-6">
      <Button variant="ghost" size="icon" className="lg:hidden" onClick={onMenu} aria-label="Open menu">
        <Menu />
      </Button>
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
        <Select value={project.id} onValueChange={(v) => setScope({ project: v })}>
          <SelectTrigger aria-label="Project" className="max-w-64">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {byOrg.map((g) => (
              <SelectGroup key={g.org.id}>
                {orgs.length > 1 && <SelectLabel>{orgName(g.org.id)}</SelectLabel>}
                {g.projects.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    <ProjectDot projectId={p.id} />
                    {p.name}
                  </SelectItem>
                ))}
              </SelectGroup>
            ))}
          </SelectContent>
        </Select>
        <Select value={envId ?? "__all__"} onValueChange={(v) => setScope({ env: v === "__all__" ? null : v })}>
          <SelectTrigger aria-label="Environment">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">All environments</SelectItem>
            {project.environments.map((e) => (
              <SelectItem key={e.id} value={e.id}>
                {e.name}
                <span className="text-xs text-muted-foreground">{e.enforcement_mode === "observe" ? "observe" : "enforce"}</span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          spacing={0}
          value={range}
          onValueChange={(v) => v && setScope({ range: v === "24h" ? null : (v as TimeRange) })}
          aria-label="Time range"
        >
          {TIME_RANGES.map((r) => (
            <ToggleGroupItem key={r} value={r} aria-label={`Last ${r}`} className="px-2.5 text-xs data-[state=on]:bg-primary data-[state=on]:text-primary-foreground">
              {r}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon" aria-label="Account and theme">
            <UserRound />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-56">
          <DropdownMenuLabel className="truncate font-normal text-muted-foreground">{me.user.email}</DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuLabel className="text-xs">Theme</DropdownMenuLabel>
          <DropdownMenuRadioGroup value={theme ?? "system"} onValueChange={setTheme}>
            <DropdownMenuRadioItem value="system">
              <Monitor /> System
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="light">
              <Sun /> Light
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="dark">
              <Moon /> Dark
            </DropdownMenuRadioItem>
          </DropdownMenuRadioGroup>
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => void logout()}>
            <LogOut /> Sign out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  );
}

function ShellSkeleton() {
  return (
    <div className="flex min-h-screen" role="status" aria-label="Loading workspace">
      <div className="hidden w-60 border-r bg-sidebar p-4 lg:block">
        <Skeleton className="mb-6 h-6 w-32" />
        {Array.from({ length: 6 }, (_, i) => (
          <Skeleton key={i} className="mb-2 h-8 w-full" />
        ))}
      </div>
      <div className="flex-1">
        <div className="flex h-14 items-center gap-2 border-b px-6">
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-8 w-40" />
        </div>
        <div className="space-y-4 p-6">
          <Skeleton className="h-28" />
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-24" />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
