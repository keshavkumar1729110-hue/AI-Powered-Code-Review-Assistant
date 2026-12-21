"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeft,
  Bot,
  Check,
  CheckCircle2,
  Download,
  FileCode2,
  Filter,
  Play,
  RefreshCw,
  Workflow,
  Wrench,
  X,
} from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { DiffViewer } from "@/components/diff-viewer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiClientError, ReviewDetail, sentinelApi } from "@/services/api";

const SEVERITY_BADGE: Record<string, "critical" | "high" | "medium" | "low" | "neutral"> = {
  critical: "critical",
  high: "high",
  medium: "medium",
  low: "low",
  info: "neutral",
};

export function ReviewDetailView({ reviewId }: { reviewId: string }) {

  const [review, setReview] = useState<ReviewDetail | null>(null);
  const [severityFilter, setSeverityFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [fixBusyId, setFixBusyId] = useState<string | null>(null);
  const [fixNotice, setFixNotice] = useState<string | null>(null);
  const mountedRef = React.useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadReview = useCallback(async () => {
    setError(null);
    try {
      const data = await sentinelApi.getReview(reviewId, {
        severity: severityFilter || undefined,
        category: categoryFilter || undefined,
      });
      setReview(data);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to load review details.");
    } finally {
      setLoading(false);
    }
  }, [reviewId, severityFilter, categoryFilter]);

  useEffect(() => {
    setLoading(true);
    loadReview();
  }, [loadReview]);

  // Poll automatically while queued / parsing / scanning
  useEffect(() => {
    if (!review) return;
    if (!["queued", "parsing", "scanning", "investigating", "verifying"].includes(review.status)) {
      return;
    }
    const timer = setTimeout(() => {
      loadReview();
    }, 1500);
    return () => clearTimeout(timer);
  }, [review, loadReview]);

  const handleDownloadMarkdown = async () => {
    try {
      const md = await sentinelApi.exportReviewMarkdown(reviewId);
      const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `sentinel-review-${reviewId}.md`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Markdown export failed.");
    }
  };

  const handleDownloadJson = async () => {
    try {
      const payload = await sentinelApi.exportReviewJson(reviewId);
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `sentinel-review-${reviewId}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "JSON export failed.");
    }
  };

  const handleApproveFix = async (fixId: string) => {
    setFixBusyId(fixId);
    setFixNotice(null);
    setError(null);
    try {
      await sentinelApi.approveFix(fixId);
      setFixNotice("Fix approved. Original snapshot remains untouched; run verification to test.");
      await loadReview();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to approve fix.");
    } finally {
      setFixBusyId(null);
    }
  };

  const handleRejectFix = async (fixId: string) => {
    setFixBusyId(fixId);
    setFixNotice(null);
    setError(null);
    try {
      await sentinelApi.rejectFix(fixId, "Rejected by reviewer");
      setFixNotice("Fix rejected.");
      await loadReview();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to reject fix.");
    } finally {
      setFixBusyId(null);
    }
  };

  const handleVerifyFix = async (fixId: string) => {
    setFixBusyId(fixId);
    setFixNotice(null);
    setError(null);
    try {
      const res = await sentinelApi.verifyFix(fixId, true);
      if (res.queued) {
        setFixNotice("Sandbox verification queued in Celery worker. Polling for completion...");
        let finalHandled = false;
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 1500));
          if (!mountedRef.current) return;
          const statusRes = await sentinelApi.getFixVerificationStatus(fixId, res.task_id);
          if (!mountedRef.current) return;
          if (statusRes.state === "running") {
            setFixNotice("Sandbox verification is running in isolated worker...");
          } else if (statusRes.state === "completed") {
            setFixNotice("Fix verified in isolated sandbox: tests passed after patch.");
            finalHandled = true;
            break;
          } else if (statusRes.state === "failed") {
            setError(
              `Sandbox verification finished with status '${statusRes.fix.verification_status}'.`
            );
            finalHandled = true;
            break;
          }
        }
        if (!finalHandled && mountedRef.current) {
          setFixNotice("Sandbox verification is still processing in background. Refresh shortly.");
        }
        if (mountedRef.current) {
          await loadReview();
        }
        return;
      }

      if (res.actually_verified) {
        setFixNotice("Fix verified in isolated sandbox: tests passed after patch.");
      } else {
        setError(`Sandbox verification finished with status '${res.fix.verification_status}'.`);
      }
      await loadReview();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Sandbox verification failed.");
    } finally {
      if (mountedRef.current) {
        setFixBusyId(null);
      }
    }
  };

  const handleGenerateFix = async (findingId: string) => {
    setFixBusyId(findingId);
    setFixNotice(null);
    setError(null);
    try {
      await sentinelApi.generateFixForFinding(findingId);
      setFixNotice("Proposed fix generated from stored snapshot. Review and approve before sandbox verification.");
      await loadReview();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Unable to generate automatic fix for this finding.");
    } finally {
      setFixBusyId(null);
    }
  };

  const handlePublishGitHub = async () => {
    setFixNotice(null);
    setError(null);
    try {
      const res = await sentinelApi.publishReviewToGitHub(reviewId);
      setFixNotice(
        `Published to ${res.repository} PR #${res.pr_number}: summary_posted=${res.summary_posted}, inline=${res.inline_published}, skipped_duplicates=${res.skipped_duplicates}.`
      );
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "GitHub publish failed.");
    }
  };

  const handleFeedback = async (findingId: string, action: "helpful" | "false_positive") => {
    setFixNotice(null);
    setError(null);
    try {
      await sentinelApi.submitFindingFeedback(findingId, {
        action,
        create_learning: action === "false_positive",
      });
      setFixNotice(
        action === "false_positive"
          ? "Marked false positive and saved repository learning."
          : "Feedback recorded."
      );
      await loadReview();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Feedback submission failed.");
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <Link
              href="/reviews"
              className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Reviews
            </Link>
            <h1 className="text-2xl font-semibold tracking-tight font-mono">
              {review ? review.repository_name : "Loading Review..."}
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link href={`/assistant?reviewId=${reviewId}`}>
              <Button variant="outline" size="sm">
                <Bot className="h-3.5 w-3.5" />
                Ask Assistant
              </Button>
            </Link>
            <Link href={`/visualizer?reviewId=${reviewId}`}>
              <Button variant="outline" size="sm">
                <Workflow className="h-3.5 w-3.5" />
                Visualizer
              </Button>
            </Link>
            <Button variant="outline" size="sm" onClick={loadReview}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button variant="outline" size="sm" onClick={handleDownloadMarkdown} disabled={!review}>
              <Download className="h-3.5 w-3.5" />
              Markdown
            </Button>
            <Button variant="outline" size="sm" onClick={handleDownloadJson} disabled={!review}>
              <Download className="h-3.5 w-3.5" />
              JSON
            </Button>
            {review?.source_type === "pr" ? (
              <Button size="sm" onClick={handlePublishGitHub}>
                Approve & Publish to GitHub
              </Button>
            ) : null}
          </div>
        </div>

        {error ? (
          <div className="flex items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-red-400">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {fixNotice ? (
          <div className="flex items-center gap-2 rounded-md border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-400">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{fixNotice}</span>
          </div>
        ) : null}

        {loading || !review ? (
          <Skeleton className="h-48 w-full" />
        ) : (
          <>
            {/* Summary Cards */}
            <div className="grid gap-4 sm:grid-cols-4">
              <Card>
                <CardHeader className="pb-1">
                  <CardTitle className="text-xs text-muted-foreground">Pipeline Status</CardTitle>
                </CardHeader>
                <CardContent>
                  <Badge variant={review.status === "completed" ? "success" : "default"}>
                    {review.status.toUpperCase()}
                  </Badge>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-1">
                  <CardTitle className="text-xs text-muted-foreground">Quality Score</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-2xl font-bold font-mono">
                    {review.quality_score !== null ? `${review.quality_score}/100` : "—"}
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-1">
                  <CardTitle className="text-xs text-muted-foreground">Files Parsed</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-2xl font-bold font-mono">{review.changed_files.length}</p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-1">
                  <CardTitle className="text-xs text-muted-foreground">Processing Time</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-2xl font-bold font-mono">
                    {review.latency_ms ? `${review.latency_ms} ms` : "—"}
                  </p>
                </CardContent>
              </Card>
            </div>

            {/* AI Multi-Agent Summary & Architecture Impact */}
            {(review.ai_report?.executive_summary || review.architecture_impact) ? (
              <div className="grid gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle className="text-sm">Multi-Agent Executive Summary</CardTitle>
                    <CardDescription>
                      Mode: <span className="font-mono">{review.token_usage?.mode || "deterministic_fallback"}</span>
                      {typeof review.token_usage?.rejected_ungrounded_count === "number"
                        ? ` · Rejected ungrounded claims: ${review.token_usage.rejected_ungrounded_count}`
                        : ""}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    <p className="text-foreground/90 leading-relaxed">
                      {review.ai_report?.executive_summary}
                    </p>
                    {review.agents_executed && review.agents_executed.length > 0 ? (
                      <div className="flex flex-wrap gap-1.5">
                        {review.agents_executed.map((agent) => (
                          <Badge key={agent} variant="neutral" className="font-mono text-[10px]">
                            {agent}
                          </Badge>
                        ))}
                      </div>
                    ) : null}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle className="text-sm">Architecture & Test Coverage Gaps</CardTitle>
                    <CardDescription>
                      {review.architecture_impact?.summary || "Cross-file dependency & test analysis"}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-2 text-xs">
                    {review.test_gaps && review.test_gaps.length > 0 ? (
                      <div className="space-y-1.5">
                        <p className="font-semibold text-muted-foreground">
                          Untested Functions ({review.test_gaps.length})
                        </p>
                        {review.test_gaps.slice(0, 4).map((gap, idx) => (
                          <div key={idx} className="flex items-center justify-between gap-2">
                            <span className="font-mono truncate">
                              {gap.file_path}:{gap.start_line} ({gap.function_name})
                            </span>
                            <Badge variant={gap.priority === "high" ? "high" : "neutral"}>
                              {gap.priority}
                            </Badge>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-muted-foreground">No untested function gaps flagged.</p>
                    )}
                  </CardContent>
                </Card>
              </div>
            ) : null}

            {/* Filters */}
            <Card>
              <CardContent className="p-4 flex flex-wrap items-center gap-3">
                <span className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                  <Filter className="h-3.5 w-3.5" />
                  Filters:
                </span>
                <select
                  value={severityFilter}
                  onChange={(e) => setSeverityFilter(e.target.value)}
                  className="h-8 rounded-md border border-border bg-background px-2.5 text-xs"
                >
                  <option value="">All Severities</option>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                  <option value="info">Info</option>
                </select>
                <select
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  className="h-8 rounded-md border border-border bg-background px-2.5 text-xs"
                >
                  <option value="">All Categories</option>
                  <option value="syntax_error">Syntax Error</option>
                  <option value="security">Security</option>
                  <option value="secret_exposure">Secret Exposure</option>
                  <option value="logic_error">Logic Error</option>
                  <option value="bug_risk">Bug Risk</option>
                  <option value="error_handling">Error Handling</option>
                  <option value="code_quality">Code Quality</option>
                  <option value="performance">Performance</option>
                  <option value="architecture">Architecture</option>
                </select>
                <span className="ml-auto text-xs text-muted-foreground font-mono">
                  {review.findings.length} finding(s)
                </span>
              </CardContent>
            </Card>

            {/* Findings List */}
            {review.findings.length === 0 ? (
              <Card>
                <CardContent className="py-10 text-center space-y-2">
                  <CheckCircle2 className="h-8 w-8 text-emerald-400 mx-auto" />
                  <p className="text-sm font-medium">No findings match the current filter</p>
                  <p className="text-xs text-muted-foreground">
                    {review.status === "completed"
                      ? "All analyzed Python modules passed without matching findings."
                      : "Analysis is currently in progress..."}
                  </p>
                </CardContent>
              </Card>
            ) : (
              <div className="space-y-4">
                {review.findings.map((finding) => (
                  <Card key={finding.id}>
                    <CardHeader className="pb-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs text-muted-foreground">
                            {finding.code}
                          </span>
                          <Badge variant={SEVERITY_BADGE[finding.severity] || "neutral"}>
                            {finding.severity.toUpperCase()}
                          </Badge>
                          <Badge variant="neutral">
                            {Math.round(finding.confidence * 100)}% confidence
                          </Badge>
                          <Badge variant="default">
                            {finding.verification_status.replace("_", "-").toUpperCase()}
                          </Badge>
                          {finding.cwe_id ? (
                            <Badge variant="neutral">{finding.cwe_id}</Badge>
                          ) : null}
                        </div>
                        <span className="font-mono text-xs text-muted-foreground">
                          {finding.file}:{finding.start_line}
                          {finding.end_line !== finding.start_line ? `–${finding.end_line}` : ""}
                        </span>
                      </div>
                      <CardTitle className="text-base pt-1">{finding.title}</CardTitle>
                      <CardDescription>
                        Category: <span className="font-mono">{finding.category}</span> · Engine:{" "}
                        <span className="font-mono">{finding.engine}</span>
                        {finding.owasp_category ? ` · ${finding.owasp_category}` : ""}
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-3 text-sm">
                      <p className="text-foreground/90">{finding.description}</p>
                      <div className="rounded-md bg-muted/60 px-3 py-2 text-xs">
                        <span className="font-semibold">Potential Impact: </span>
                        <span className="text-muted-foreground">{finding.impact}</span>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => handleFeedback(finding.id, "helpful")}
                        >
                          Helpful
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => handleFeedback(finding.id, "false_positive")}
                        >
                          False Positive (Save Learning)
                        </Button>
                        <Badge variant="neutral" className="text-[10px]">
                          Status: {finding.status}
                        </Badge>
                      </div>

                      <div className="space-y-2">
                        <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                          Supporting Evidence ({finding.evidence.length})
                        </p>
                        {finding.evidence.map((ev) => (
                          <div key={ev.id} className="space-y-1.5">
                            <p className="text-xs text-muted-foreground">
                              <span className="font-mono text-primary">[{ev.source}]</span>{" "}
                              {ev.summary}
                            </p>
                            {ev.code_snippet ? (
                              <pre className="overflow-x-auto rounded-md border border-border bg-[#080C14] p-3 font-mono text-xs text-slate-200">
                                <code>{ev.code_snippet}</code>
                              </pre>
                            ) : null}
                          </div>
                        ))}
                      </div>

                      {finding.suggested_fixes && finding.suggested_fixes.length > 0 ? (
                        <div className="space-y-3 pt-3 border-t border-border">
                          <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                            Proposed Fix ({finding.suggested_fixes.length})
                          </p>
                          {finding.suggested_fixes.map((fix) => (
                            <div key={fix.id} className="space-y-2.5 rounded-md border border-border p-3 bg-muted/20">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <p className="text-xs text-foreground/90">{fix.explanation}</p>
                                <div className="flex items-center gap-1.5">
                                  <Badge variant={fix.is_approved ? "default" : "neutral"}>
                                    {fix.is_approved ? "APPROVED" : "NEEDS APPROVAL"}
                                  </Badge>
                                  <Badge
                                    variant={
                                      fix.verification_status === "passed"
                                        ? "success"
                                        : fix.verification_status === "failed"
                                          ? "critical"
                                          : "neutral"
                                    }
                                  >
                                    {fix.verification_status.toUpperCase()}
                                  </Badge>
                                </div>
                              </div>
                              <DiffViewer diffPatch={fix.diff_patch} />
                              <div className="flex flex-wrap gap-2">
                                {!fix.is_approved ? (
                                  <>
                                    <Button
                                      size="sm"
                                      onClick={() => handleApproveFix(fix.id)}
                                      disabled={fixBusyId === fix.id}
                                    >
                                      <Check className="h-3.5 w-3.5" />
                                      Approve
                                    </Button>
                                    <Button
                                      size="sm"
                                      variant="outline"
                                      onClick={() => handleRejectFix(fix.id)}
                                      disabled={fixBusyId === fix.id}
                                    >
                                      <X className="h-3.5 w-3.5" />
                                      Reject
                                    </Button>
                                  </>
                                ) : (
                                  <Button
                                    size="sm"
                                    onClick={() => handleVerifyFix(fix.id)}
                                    disabled={fixBusyId === fix.id}
                                  >
                                    <Play className="h-3.5 w-3.5" />
                                    {fixBusyId === fix.id ? "Verifying..." : "Verify in Sandbox"}
                                  </Button>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <div className="pt-2 border-t border-border flex items-center justify-between gap-2">
                          <span className="text-xs text-muted-foreground">
                            No proposed fix generated yet for this finding.
                          </span>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => handleGenerateFix(finding.id)}
                            disabled={fixBusyId === finding.id}
                          >
                            <Wrench className="h-3.5 w-3.5" />
                            {fixBusyId === finding.id ? "Generating..." : "Generate Fix"}
                          </Button>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                ))}
              </div>
            )}

            {/* Analyzed Files */}
            <Card>
              <CardHeader>
                <CardTitle className="text-sm flex items-center gap-2">
                  <FileCode2 className="h-4 w-4 text-primary" />
                  Analyzed Python Files ({review.changed_files.length})
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="divide-y divide-border text-xs font-mono">
                  {review.changed_files.map((cf) => (
                    <div key={cf.id} className="py-2 flex items-center justify-between gap-4">
                      <span>{cf.file_path}</span>
                      <span className="text-muted-foreground">{cf.additions} lines</span>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </>
        )}
      </div>
    </AppShell>
  );
}
