"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  BarChart3,
  CheckCircle2,
  Clock,
  GitPullRequest,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
} from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { AnalyticsOverview, ApiClientError, RepositoryItem, sentinelApi } from "@/services/api";

const SEVERITY_COLORS: Record<string, string> = {
  critical: "bg-rose-500",
  high: "bg-red-500",
  medium: "bg-amber-500",
  low: "bg-slate-500",
  info: "bg-gray-500",
};

export default function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [repos, setRepos] = useState<RepositoryItem[]>([]);
  const [windowDays, setWindowDays] = useState(30);
  const [selectedRepoId, setSelectedRepoId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, rp] = await Promise.all([
        sentinelApi.getAnalyticsOverview(windowDays, selectedRepoId || undefined),
        sentinelApi.listRepositories(),
      ]);
      setData(ov);
      setRepos(rp);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to load analytics.");
    } finally {
      setLoading(false);
    }
  }, [windowDays, selectedRepoId]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  const maxLatencyTrend = data
    ? Math.max(1, ...data.trends.map((t) => t.avg_latency_ms || 0))
    : 1;

  return (
    <AppShell onOrgChanged={loadAnalytics}>
      <div className="space-y-6">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
              <BarChart3 className="h-6 w-6 text-primary" />
              Engineering Intelligence Analytics
            </h1>
            <p className="text-sm text-muted-foreground">
              Repository and organization quality trends, security posture, fix verification, and latency metrics.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter by repository"
              value={selectedRepoId}
              onChange={(e) => setSelectedRepoId(e.target.value)}
              className="h-9 rounded-md border border-border bg-background px-3 text-xs"
            >
              <option value="">All Repositories</option>
              {repos.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.full_name}
                </option>
              ))}
            </select>

            <select
              aria-label="Time window"
              value={windowDays}
              onChange={(e) => setWindowDays(Number(e.target.value))}
              className="h-9 rounded-md border border-border bg-background px-3 text-xs"
            >
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
              <option value={365}>Last 365 days</option>
            </select>

            <Button variant="outline" size="sm" onClick={loadAnalytics} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </Button>
          </div>
        </div>

        {error ? (
          <div className="flex items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-red-400">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {loading || !data ? (
          <Skeleton className="h-96 w-full" />
        ) : (
          <>
            {/* KPI Strip */}
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Card>
                <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
                  <CardTitle className="text-xs font-medium text-muted-foreground">
                    Total Reviews ({data.window_days}d)
                  </CardTitle>
                  <GitPullRequest className="h-4 w-4 text-primary" />
                </CardHeader>
                <CardContent>
                  <p className="text-2xl font-bold font-mono">{data.total_reviews}</p>
                  <p className="text-xs text-muted-foreground mt-1">
                    {data.completed_reviews} completed · {data.failed_reviews} failed
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
                  <CardTitle className="text-xs font-medium text-muted-foreground">
                    Security Issues
                  </CardTitle>
                  <ShieldAlert className="h-4 w-4 text-rose-400" />
                </CardHeader>
                <CardContent>
                  <p className="text-2xl font-bold font-mono">{data.security_issues_count}</p>
                  <p className="text-xs text-muted-foreground mt-1">
                    {data.open_security_issues} open · {data.open_high_risk_issues} high/critical total
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
                  <CardTitle className="text-xs font-medium text-muted-foreground">
                    Fix Acceptance & Verification
                  </CardTitle>
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                </CardHeader>
                <CardContent>
                  <p className="text-2xl font-bold font-mono">
                    {Math.round(data.fix_metrics.acceptance_rate * 100)}% /{" "}
                    {Math.round(data.fix_metrics.verification_rate * 100)}%
                  </p>
                  <p className="text-xs text-muted-foreground mt-1">
                    {data.fix_metrics.approved_fixes} approved · {data.fix_metrics.passed_fixes} sandbox-passed ({data.fix_metrics.total_fixes} total)
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
                  <CardTitle className="text-xs font-medium text-muted-foreground">
                    Review Processing Time
                  </CardTitle>
                  <Clock className="h-4 w-4 text-primary" />
                </CardHeader>
                <CardContent>
                  <p className="text-2xl font-bold font-mono">
                    {data.latency_metrics.avg_ms !== null ? `${data.latency_metrics.avg_ms} ms` : "—"}
                  </p>
                  <p className="text-xs text-muted-foreground mt-1">
                    p50: {data.latency_metrics.p50_ms ?? "—"} ms · p95: {data.latency_metrics.p95_ms ?? "—"} ms
                  </p>
                </CardContent>
              </Card>
            </div>

            {/* Quality Trends & Latency Trends */}
            <div className="grid gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base flex items-center gap-2">
                    <TrendingUp className="h-4 w-4 text-primary" />
                    Quality Score Trends
                  </CardTitle>
                  <CardDescription>
                    Average quality score per day (current window avg:{" "}
                    {data.avg_quality_score !== null ? `${data.avg_quality_score}/100` : "N/A"})
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {data.trends.length === 0 ? (
                    <p className="text-xs text-muted-foreground py-8 text-center">
                      No review history in this time window yet.
                    </p>
                  ) : (
                    <div className="space-y-3">
                      {data.trends.map((pt) => (
                        <div key={pt.date} className="space-y-1">
                          <div className="flex items-center justify-between text-xs font-mono">
                            <span>{pt.date}</span>
                            <span>
                              {pt.avg_quality_score !== null ? `${pt.avg_quality_score}/100` : "—"} (
                              {pt.reviews_count} review{pt.reviews_count === 1 ? "" : "s"}, {pt.findings_count} findings)
                            </span>
                          </div>
                          <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
                            <div
                              className="h-full bg-primary transition-all"
                              style={{ width: `${Math.max(2, pt.avg_quality_score || 0)}%` }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base flex items-center gap-2">
                    <Clock className="h-4 w-4 text-primary" />
                    Processing Time & Fix Pipeline
                  </CardTitle>
                  <CardDescription>
                    Daily latency and verification status distribution
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {data.trends.length === 0 ? (
                    <p className="text-xs text-muted-foreground py-4 text-center">
                      No latency samples recorded yet.
                    </p>
                  ) : (
                    <div className="space-y-2.5">
                      {data.trends.map((pt) => {
                        const pct = Math.round(((pt.avg_latency_ms || 0) / maxLatencyTrend) * 100);
                        return (
                          <div key={pt.date} className="space-y-1">
                            <div className="flex items-center justify-between text-xs font-mono">
                              <span>{pt.date}</span>
                              <span>{pt.avg_latency_ms ?? 0} ms</span>
                            </div>
                            <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
                              <div
                                className="h-full bg-emerald-500 transition-all"
                                style={{ width: `${Math.max(4, pct)}%` }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  <div className="border-t border-border pt-3 grid grid-cols-2 gap-2 text-xs">
                    {Object.entries(data.findings_by_verification_status).map(([status, count]) => (
                      <div
                        key={status}
                        className="flex items-center justify-between rounded bg-muted/40 px-2.5 py-1.5"
                      >
                        <span className="font-mono uppercase text-[10px] text-muted-foreground">
                          {status.replace("_", "-")}
                        </span>
                        <span className="font-mono font-semibold">{count}</span>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            </div>

            {/* Severity & CWE Posture */}
            <div className="grid gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Findings by Severity</CardTitle>
                  <CardDescription>{data.total_findings} total findings in window</CardDescription>
                </CardHeader>
                <CardContent className="space-y-2.5">
                  {Object.entries(data.findings_by_severity).map(([sev, count]) => {
                    const pct = data.total_findings > 0 ? Math.round((count / data.total_findings) * 100) : 0;
                    return (
                      <div key={sev} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="capitalize font-medium">{sev}</span>
                          <span className="font-mono text-muted-foreground">
                            {count} ({pct}%)
                          </span>
                        </div>
                        <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
                          <div
                            className={`h-full ${SEVERITY_COLORS[sev] || "bg-primary"}`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Top Security CWE & Categories</CardTitle>
                  <CardDescription>Aggregated at organization/repo level only</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  {data.top_cwe_categories.length > 0 ? (
                    <div className="flex flex-wrap gap-2">
                      {data.top_cwe_categories.map((c) => (
                        <Badge key={c.cwe_id} variant="high">
                          {c.cwe_id}: {c.count}
                        </Badge>
                      ))}
                    </div>
                  ) : (
                    <p className="text-muted-foreground">No CWE-mapped findings recorded.</p>
                  )}

                  <div className="divide-y divide-border pt-2">
                    {Object.entries(data.findings_by_category).map(([cat, count]) => (
                      <div key={cat} className="py-1.5 flex items-center justify-between">
                        <span className="font-mono">{cat}</span>
                        <span className="font-mono font-semibold">{count}</span>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            </div>

            {/* Review History */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Review History</CardTitle>
                <CardDescription>Latest {data.review_history.length} review runs</CardDescription>
              </CardHeader>
              <CardContent>
                {data.review_history.length === 0 ? (
                  <p className="text-xs text-muted-foreground py-4">No reviews found.</p>
                ) : (
                  <div className="divide-y divide-border">
                    {data.review_history.map((rev) => (
                      <Link
                        key={rev.id}
                        href={`/reviews/detail?id=${encodeURIComponent(rev.id)}`}
                        className="py-3 flex flex-wrap items-center justify-between gap-4 text-xs hover:bg-muted/40 px-2 rounded-md transition-colors"
                      >
                        <div>
                          <p className="font-mono font-medium">{rev.repository_name}</p>
                          <p className="text-muted-foreground">
                            {rev.source_type} · {new Date(rev.started_at).toLocaleString()}
                          </p>
                        </div>
                        <div className="flex items-center gap-3 font-mono">
                          <span>{rev.findings_count} findings</span>
                          <span>{rev.quality_score !== null ? `${rev.quality_score}/100` : "—"}</span>
                          <span>{rev.latency_ms ? `${rev.latency_ms}ms` : "—"}</span>
                          <Badge variant={rev.status === "completed" ? "success" : "default"}>
                            {rev.status}
                          </Badge>
                        </div>
                      </Link>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </>
        )}
      </div>
    </AppShell>
  );
}
