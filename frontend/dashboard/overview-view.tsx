"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  FolderGit2,
  GitPullRequest,
  Plus,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  AnalyticsOverview,
  ApiClientError,
  RepositoryItem,
  ReviewItem,
  sentinelApi,
} from "@/services/api";

const SEVERITY_ORDER = ["critical", "high", "medium", "low", "info"] as const;

export function OverviewView() {
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [repos, setRepos] = useState<RepositoryItem[]>([]);
  const [reviews, setReviews] = useState<ReviewItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, rp, rv] = await Promise.all([
        sentinelApi.getAnalyticsOverview(30),
        sentinelApi.listRepositories(),
        sentinelApi.listReviews(),
      ]);
      setOverview(ov);
      setRepos(rp);
      setReviews(rv);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError("Failed to fetch dashboard telemetry from Sentinel AI API.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  return (
    <AppShell onOrgChanged={loadData}>
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Engineering Health Overview</h1>
            <p className="text-sm text-muted-foreground">
              Real-time workspace telemetry across connected repositories, reviews, and verified fixes.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={loadData} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </Button>
            <Link href="/analytics">
              <Button variant="outline" size="sm">
                View Analytics
              </Button>
            </Link>
            <Link href="/repositories">
              <Button size="sm">
                <Plus className="h-3.5 w-3.5" />
                Connect Repository
              </Button>
            </Link>
          </div>
        </div>

        {error ? (
          <Card className="border-destructive/40 bg-destructive/10">
            <CardContent className="p-4 flex items-center justify-between gap-4">
              <div className="flex items-center gap-2 text-sm text-red-400">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
              <Button variant="outline" size="sm" onClick={loadData}>
                Retry
              </Button>
            </CardContent>
          </Card>
        ) : null}

        {/* KPI Strip */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {loading || !overview ? (
            Array.from({ length: 4 }).map((_, i) => (
              <Card key={i}>
                <CardHeader className="pb-2">
                  <Skeleton className="h-4 w-28" />
                </CardHeader>
                <CardContent>
                  <Skeleton className="h-8 w-16" />
                </CardContent>
              </Card>
            ))
          ) : (
            <>
              <Card>
                <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
                  <CardTitle className="text-xs font-medium text-muted-foreground">
                    Connected Repositories
                  </CardTitle>
                  <FolderGit2 className="h-4 w-4 text-primary" />
                </CardHeader>
                <CardContent>
                  <div className="text-2xl font-bold font-mono">{overview.total_repositories}</div>
                  <p className="text-xs text-muted-foreground mt-1">Active org projects</p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
                  <CardTitle className="text-xs font-medium text-muted-foreground">
                    Reviews (30d)
                  </CardTitle>
                  <GitPullRequest className="h-4 w-4 text-primary" />
                </CardHeader>
                <CardContent>
                  <div className="text-2xl font-bold font-mono">{overview.total_reviews}</div>
                  <p className="text-xs text-muted-foreground mt-1">
                    {overview.completed_reviews} completed
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
                  <CardTitle className="text-xs font-medium text-muted-foreground">
                    Open High-Risk Issues
                  </CardTitle>
                  <ShieldAlert className="h-4 w-4 text-rose-400" />
                </CardHeader>
                <CardContent>
                  <div className="text-2xl font-bold font-mono">{overview.open_high_risk_issues}</div>
                  <p className="text-xs text-muted-foreground mt-1">
                    {overview.total_findings} total findings
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
                  <CardTitle className="text-xs font-medium text-muted-foreground">
                    Verified Fixes
                  </CardTitle>
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                </CardHeader>
                <CardContent>
                  <div className="text-2xl font-bold font-mono">{overview.verified_fixes}</div>
                  <p className="text-xs text-muted-foreground mt-1">
                    {Math.round(overview.fix_verification_rate * 100)}% sandbox pass rate
                  </p>
                </CardContent>
              </Card>
            </>
          )}
        </div>

        {/* Severity Distribution & Recent Activity */}
        <div className="grid gap-6 lg:grid-cols-3">
          <Card>
            <CardHeader>
              <CardTitle>Findings by Severity</CardTitle>
              <CardDescription>
                Separated from confidence and verification state
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {loading || !overview ? (
                <Skeleton className="h-36 w-full" />
              ) : (
                SEVERITY_ORDER.map((sev) => {
                  const count = overview.findings_by_severity[sev] || 0;
                  const pct =
                    overview.total_findings > 0
                      ? Math.round((count / overview.total_findings) * 100)
                      : 0;
                  return (
                    <div key={sev} className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="capitalize font-medium">{sev}</span>
                        <span className="font-mono text-muted-foreground">{count}</span>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-muted overflow-hidden">
                        <div
                          className="h-full bg-primary transition-all"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })
              )}
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader className="flex-row items-center justify-between space-y-0">
              <div>
                <CardTitle>Repository Portfolio</CardTitle>
                <CardDescription>
                  Active repositories configured for Python archive uploads, GitHub PR webhooks, and multi-agent reviews
                </CardDescription>
              </div>
              <Link href="/repositories" className="text-xs text-primary hover:underline">
                View all
              </Link>
            </CardHeader>
            <CardContent>
              {loading ? (
                <Skeleton className="h-36 w-full" />
              ) : repos.length === 0 ? (
                <div className="rounded-lg border border-dashed border-border p-8 text-center space-y-3">
                  <FolderGit2 className="h-8 w-8 text-muted-foreground mx-auto" />
                  <div className="space-y-1">
                    <p className="text-sm font-medium">No repositories connected yet</p>
                    <p className="text-xs text-muted-foreground">
                      Register your first Python project or GitHub repository to start automated static, security, and AI code reviews.
                    </p>
                  </div>
                  <Link href="/repositories">
                    <Button size="sm">Connect Repository</Button>
                  </Link>
                </div>
              ) : (
                <div className="divide-y divide-border">
                  {repos.slice(0, 5).map((repo) => (
                    <div
                      key={repo.id}
                      className="py-3 flex items-center justify-between gap-4 text-sm"
                    >
                      <div className="min-w-0">
                        <p className="font-mono text-xs font-semibold truncate">{repo.full_name}</p>
                        <p className="text-xs text-muted-foreground">
                          {repo.provider} · {repo.primary_language} · branch{" "}
                          <span className="font-mono">{repo.default_branch}</span>
                        </p>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <Badge variant={repo.open_high_risk_count > 0 ? "high" : "neutral"}>
                          {repo.open_high_risk_count} high-risk
                        </Badge>
                        <Badge variant="default">
                          {repo.last_review_status || "ready"}
                        </Badge>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Recent Reviews */}
        <Card>
          <CardHeader>
            <CardTitle>Recent Reviews</CardTitle>
            <CardDescription>
              Auditable execution runs across the 10-stage Sentinel AI pipeline
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-24 w-full" />
            ) : reviews.length === 0 ? (
              <p className="text-xs text-muted-foreground py-4">
                No reviews have been executed yet. Upload a Python project on the{" "}
                <Link href="/reviews" className="text-primary hover:underline">
                  Reviews page
                </Link>{" "}
                to start automated AST, Ruff, and Bandit analysis.
              </p>
            ) : (
              <div className="divide-y divide-border">
                {reviews.slice(0, 5).map((rev) => (
                  <Link
                    key={rev.id}
                    href={`/reviews/detail?id=${encodeURIComponent(rev.id)}`}
                    className="py-3 flex items-center justify-between text-xs hover:bg-muted/40 px-2 rounded-md transition-colors"
                  >
                    <div>
                      <p className="font-mono font-medium">{rev.repository_name}</p>
                      <p className="text-muted-foreground">
                        {rev.source_type} · {rev.findings_count} findings
                        {rev.quality_score !== null ? ` · Score ${rev.quality_score}/100` : ""}
                      </p>
                    </div>
                    <Badge variant={rev.status === "completed" ? "success" : "default"}>
                      {rev.status}
                    </Badge>
                  </Link>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
