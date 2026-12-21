"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  Check,
  CheckCircle2,
  Play,
  RefreshCw,
  Terminal,
  Wrench,
  X,
} from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { DiffViewer } from "@/components/diff-viewer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiClientError, FixWithContext, sentinelApi } from "@/services/api";

export default function VerificationWorkbenchPage() {
  const [fixes, setFixes] = useState<FixWithContext[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [verifyStates, setVerifyStates] = useState<
    Record<string, "queued" | "running" | "completed" | "failed">
  >({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const mountedRef = React.useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadFixes = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setFixes(await sentinelApi.listFixes());
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to load suggested fixes.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadFixes();
  }, [loadFixes]);

  const handleGenerateMissing = async () => {
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const res = await sentinelApi.generateMissingFixes();
      if (res.created_count > 0) {
        setNotice(
          `Generated ${res.created_count} new fix proposal(s) from existing review snapshots.`
        );
      } else {
        setNotice(
          "No additional automatic fix proposals could be synthesized for existing findings."
        );
      }
      await loadFixes();
    } catch (err) {
      setError(
        err instanceof ApiClientError ? err.message : "Failed to generate missing fix proposals."
      );
    } finally {
      setGenerating(false);
    }
  };

  const handleApprove = async (fixId: string) => {
    setBusyId(fixId);
    setError(null);
    setNotice(null);
    try {
      await sentinelApi.approveFix(fixId);
      setNotice("Fix approved. Original project files remain untouched until you apply or verify.");
      await loadFixes();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Approval failed.");
    } finally {
      setBusyId(null);
    }
  };

  const handleReject = async (fixId: string) => {
    setBusyId(fixId);
    setError(null);
    setNotice(null);
    try {
      await sentinelApi.rejectFix(fixId, "Rejected in Fix Verification workbench");
      setNotice("Fix rejected and logged.");
      await loadFixes();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Rejection failed.");
    } finally {
      setBusyId(null);
    }
  };

  const handleVerify = async (fixId: string) => {
    setBusyId(fixId);
    setError(null);
    setNotice(null);
    try {
      const res = await sentinelApi.verifyFix(fixId, true);
      if (res.queued) {
        setVerifyStates((prev) => ({ ...prev, [fixId]: "queued" }));
        setNotice("Sandbox verification queued in Celery worker. Polling for completion...");
        const maxAttempts = 40;
        let finalHandled = false;
        for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 1500));
          if (!mountedRef.current) return;
          const statusRes = await sentinelApi.getFixVerificationStatus(fixId, res.task_id);
          if (!mountedRef.current) return;
          setVerifyStates((prev) => ({ ...prev, [fixId]: statusRes.state }));
          if (statusRes.state === "running") {
            setNotice("Sandbox verification is running in isolated worker...");
          } else if (statusRes.state === "completed") {
            setNotice(
              "Sandbox verification PASSED: reproduction failed before patch and tests passed after patch."
            );
            finalHandled = true;
            break;
          } else if (statusRes.state === "failed") {
            setError(
              `Sandbox verification finished with status '${statusRes.fix.verification_status}'. Review sandbox logs below.`
            );
            finalHandled = true;
            break;
          }
        }
        if (!finalHandled && mountedRef.current) {
          setNotice("Sandbox verification is still processing in background. Click Refresh shortly.");
        }
        if (mountedRef.current) {
          await loadFixes();
        }
        return;
      }

      const terminalState = res.actually_verified ? "completed" : "failed";
      setVerifyStates((prev) => ({ ...prev, [fixId]: terminalState }));
      if (res.actually_verified) {
        setNotice(
          "Sandbox verification PASSED: reproduction failed before patch and tests passed after patch."
        );
      } else {
        setError(
          `Verification finished with status '${res.fix.verification_status}'. Review sandbox logs below.`
        );
      }
      await loadFixes();
    } catch (err) {
      setVerifyStates((prev) => ({ ...prev, [fixId]: "failed" }));
      setError(err instanceof ApiClientError ? err.message : "Sandbox verification failed.");
    } finally {
      if (mountedRef.current) {
        setBusyId(null);
      }
    }
  };

  return (
    <AppShell onOrgChanged={loadFixes}>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
              <Wrench className="h-6 w-6 text-primary" />
              Fix Assistant & Sandbox Verification
            </h1>
            <p className="text-sm text-muted-foreground">
              Review proposed diffs, approve or reject changes explicitly, and verify fixes in isolated sandboxes. Original snapshots are never silently modified.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={handleGenerateMissing}
              disabled={loading || generating}
            >
              <Wrench className={`h-3.5 w-3.5 ${generating ? "animate-pulse" : ""}`} />
              {generating ? "Generating..." : "Generate Missing Fixes"}
            </Button>
            <Button variant="outline" size="sm" onClick={loadFixes} disabled={loading}>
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

        {notice ? (
          <div className="flex items-center gap-2 rounded-md border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-400">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{notice}</span>
          </div>
        ) : null}

        {loading ? (
          <Skeleton className="h-48 w-full" />
        ) : fixes.length === 0 ? (
          <Card>
            <CardContent className="py-12 text-center space-y-2 text-muted-foreground">
              <Wrench className="h-8 w-8 mx-auto" />
              <p className="text-sm font-medium text-foreground">No proposed fixes yet</p>
              <p className="text-xs">
                Click <span className="font-medium text-foreground">Generate Missing Fixes</span>{" "}
                to synthesize patches for existing reviews, or upload a Python project on the{" "}
                <Link href="/reviews" className="text-primary hover:underline">
                  Reviews page
                </Link>
                .
              </p>
              <div className="pt-2">
                <Button size="sm" onClick={handleGenerateMissing} disabled={generating}>
                  <Wrench className="h-3.5 w-3.5" />
                  {generating ? "Generating Fixes..." : "Generate Missing Fixes"}
                </Button>
              </div>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-4">
            {fixes.map((fix) => (
              <Card key={fix.id}>
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      {fix.finding ? (
                        <span className="font-mono text-xs text-muted-foreground">
                          {fix.finding.code}
                        </span>
                      ) : null}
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
                      <Badge variant={fix.is_approved ? "default" : "neutral"}>
                        {fix.is_approved ? "APPROVED" : "AWAITING APPROVAL"}
                      </Badge>
                      {verifyStates[fix.id] &&
                      (verifyStates[fix.id] === "queued" || verifyStates[fix.id] === "running") ? (
                        <Badge variant="medium">
                          {verifyStates[fix.id].toUpperCase()}
                        </Badge>
                      ) : null}
                    </div>
                    {fix.finding ? (
                      <Link
                        href={`/reviews/detail?id=${encodeURIComponent(fix.finding.review_id)}`}
                        className="inline-flex items-center gap-1 font-mono text-xs text-primary hover:underline"
                      >
                        {fix.finding.file}:{fix.finding.start_line}
                        <ArrowRight className="h-3 w-3" />
                      </Link>
                    ) : null}
                  </div>
                  <CardTitle className="text-base pt-1">
                    {fix.finding?.title || "Proposed Fix"}
                  </CardTitle>
                  <CardDescription>{fix.explanation}</CardDescription>
                </CardHeader>

                <CardContent className="space-y-4">
                  <DiffViewer diffPatch={fix.diff_patch} />

                  {fix.generated_test_code ? (
                    <div className="space-y-1.5">
                      <p className="text-xs font-semibold text-muted-foreground">
                        Generated Pytest Verification Case
                      </p>
                      <pre className="overflow-x-auto rounded-md border border-border bg-[#080C14] p-3 font-mono text-xs text-slate-200">
                        <code>{fix.generated_test_code}</code>
                      </pre>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap items-center gap-2">
                    {!fix.is_approved ? (
                      <>
                        <Button
                          size="sm"
                          onClick={() => handleApprove(fix.id)}
                          disabled={busyId === fix.id}
                        >
                          <Check className="h-3.5 w-3.5" />
                          Approve Fix
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => handleReject(fix.id)}
                          disabled={busyId === fix.id}
                        >
                          <X className="h-3.5 w-3.5" />
                          Reject
                        </Button>
                      </>
                    ) : (
                      <Button
                        size="sm"
                        onClick={() => handleVerify(fix.id)}
                        disabled={busyId === fix.id}
                      >
                        <Play className="h-3.5 w-3.5" />
                        {busyId === fix.id
                          ? verifyStates[fix.id] === "queued"
                            ? "Queued in Worker..."
                            : verifyStates[fix.id] === "running"
                              ? "Running Sandbox Tests..."
                              : "Starting Verification..."
                          : "Run Sandbox Verification"}
                      </Button>
                    )}
                  </div>

                  {fix.test_runs && fix.test_runs.length > 0 ? (
                    <div className="space-y-2 pt-2 border-t border-border">
                      <p className="text-xs font-semibold flex items-center gap-1.5 text-muted-foreground">
                        <Terminal className="h-3.5 w-3.5" />
                        Sandbox Test Execution Logs
                      </p>
                      {fix.test_runs.map((run) => (
                        <div
                          key={run.id}
                          className="rounded-md border border-border bg-muted/40 p-3 text-xs space-y-1"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-semibold">
                              {run.run_type} · {run.runner_image}
                            </span>
                            <Badge variant={run.exit_code === 0 ? "success" : "medium"}>
                              exit={run.exit_code} · {run.passed_count} passed / {run.failed_count}{" "}
                              failed · {run.duration_ms}ms
                            </Badge>
                          </div>
                          {run.stdout_excerpt ? (
                            <pre className="overflow-x-auto font-mono text-[11px] text-muted-foreground">
                              {run.stdout_excerpt}
                            </pre>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
