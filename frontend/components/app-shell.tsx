"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  Bot,
  FolderGit2,
  GitPullRequest,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Settings,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  Workflow,
  Wrench,
  X,
} from "lucide-react";

import { useTheme } from "@/components/theme-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  getStoredSession,
  HealthPayload,
  OrganizationSummary,
  sentinelApi,
  setActiveOrganizationId,
  UserSummary,
} from "@/services/api";
import { cn } from "@/lib/utils";

interface NavItem {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  stageTag?: string;
}

const NAV_ITEMS: NavItem[] = [
  { label: "Overview", href: "/", icon: LayoutDashboard },
  { label: "Repositories", href: "/repositories", icon: FolderGit2 },
  { label: "Reviews", href: "/reviews", icon: GitPullRequest },
  { label: "Security Center", href: "/security", icon: ShieldAlert },
  { label: "Fix Verification", href: "/verification", icon: Wrench },
  { label: "AI Assistant", href: "/assistant", icon: Bot },
  { label: "Execution Visualizer", href: "/visualizer", icon: Workflow },
  { label: "Rules & Learnings", href: "/rules", icon: SlidersHorizontal },
  { label: "Analytics", href: "/analytics", icon: BarChart3 },
  { label: "Organization & RBAC", href: "/settings", icon: Settings },
];

export function AppShell({
  children,
  onOrgChanged,
}: {
  children: React.ReactNode;
  onOrgChanged?: () => void;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, toggleTheme } = useTheme();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [user, setUser] = useState<UserSummary | null>(null);
  const [orgs, setOrgs] = useState<OrganizationSummary[]>([]);
  const [activeOrgId, setActiveOrgId] = useState<string>("");
  const [health, setHealth] = useState<HealthPayload | null>(null);

  useEffect(() => {
    const session = getStoredSession();
    if (!session.accessToken) {
      router.replace("/login");
      return;
    }
    setUser(session.user);
    setOrgs(session.organizations);
    setActiveOrgId(session.activeOrgId || session.organizations[0]?.id || "");

    sentinelApi
      .getMe()
      .then((me) => {
        setUser(me.user);
        setOrgs(me.organizations);
        if (!session.activeOrgId && me.organizations[0]) {
          setActiveOrganizationId(me.organizations[0].id);
          setActiveOrgId(me.organizations[0].id);
        }
      })
      .catch(() => {
        router.replace("/login");
      });

    sentinelApi
      .getHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, [router]);

  const handleOrgChange = (nextOrgId: string) => {
    setActiveOrganizationId(nextOrgId);
    setActiveOrgId(nextOrgId);
    onOrgChanged?.();
  };

  const handleLogout = async () => {
    await sentinelApi.logout();
    router.replace("/login");
  };

  return (
    <div className="min-h-screen flex bg-background text-foreground">
      {/* Sidebar */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 w-64 border-r border-border bg-card flex flex-col transition-transform lg:static lg:translate-x-0",
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-border px-4">
          <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
            <ShieldCheck className="h-5 w-5 text-primary" />
            <span>Sentinel AI</span>
            <Badge variant="neutral" className="text-[10px]">
              v1.0
            </Badge>
          </Link>
          <button
            className="lg:hidden text-muted-foreground hover:text-foreground"
            onClick={() => setMobileOpen(false)}
            aria-label="Close sidebar"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 p-3 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/"
                ? pathname === "/"
                : pathname.startsWith(item.href.split("?")[0]);
            return (
              <Link
                key={item.label}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={cn(
                  "flex items-center justify-between rounded-md px-3 py-2 text-sm font-medium transition-colors",
                  active
                    ? "bg-primary/15 text-primary"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                )}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4" />
                  {item.label}
                </span>
                {item.stageTag ? (
                  <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                    {item.stageTag}
                  </span>
                ) : null}
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-border p-3 space-y-2">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5" />
              API Status
            </span>
            <Badge variant={health?.status === "ok" ? "success" : "medium"}>
              {health ? `${health.status} · DB ${health.database}` : "checking..."}
            </Badge>
          </div>
          {user ? (
            <div className="flex items-center justify-between pt-1">
              <div className="min-w-0">
                <p className="truncate text-xs font-medium">{user.full_name}</p>
                <p className="truncate text-[11px] text-muted-foreground">{user.email}</p>
              </div>
              <Button variant="ghost" size="icon" onClick={handleLogout} title="Sign out">
                <LogOut className="h-4 w-4" />
              </Button>
            </div>
          ) : null}
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-border bg-card/60 backdrop-blur px-4 lg:px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <button
              className="lg:hidden text-muted-foreground hover:text-foreground"
              onClick={() => setMobileOpen(true)}
              aria-label="Open sidebar"
            >
              <Menu className="h-5 w-5" />
            </button>
            {orgs.length > 0 ? (
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground hidden sm:inline">Organization:</span>
                <select
                  aria-label="Active Organization"
                  value={activeOrgId}
                  onChange={(e) => handleOrgChange(e.target.value)}
                  className="h-8 rounded-md border border-border bg-background px-2.5 text-xs font-medium text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                >
                  {orgs.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name} ({o.role})
                    </option>
                  ))}
                </select>
              </div>
            ) : null}
          </div>

          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="icon"
              onClick={toggleTheme}
              aria-label="Toggle dark or light theme"
              title={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-7xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
