"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, ArrowRight, ShieldAlert, ShieldCheck } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiClientError, FindingItem, sentinelApi } from "@/services/api";

export default function SecurityCenterPage() {
  const [findings, setFindings] = useState<FindingItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSecurityFindings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sec, secrets] = await Promise.all([
        sentinelApi.listFindings({ category: "security" }),
        sentinelApi.listFindings({ category: "secret_exposure" }),
      ]);
      setFindings([...secrets, ...sec]);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to load security findings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSecurityFindings();
  }, [loadSecurityFindings]);

  return (
    <AppShell onOrgChanged={loadSecurityFindings}>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <ShieldAlert className="h-6 w-6 text-rose-400" />
            Security Center
          </h1>
          <p className="text-sm text-muted-foreground">
            SAST security findings (Bandit / Ruff) and redacted secret exposures mapped to CWE and OWASP categories.
          </p>
        </div>

        {error ? (
          <div className="flex items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-red-400">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle>Detected Security Issues & Secret Exposures</CardTitle>
            <CardDescription>{findings.length} security finding(s) in active organization</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-36 w-full" />
            ) : findings.length === 0 ? (
              <div className="py-10 text-center space-y-2 text-muted-foreground">
                <ShieldCheck className="h-8 w-8 text-emerald-400 mx-auto" />
                <p className="text-sm font-medium text-foreground">No security vulnerabilities detected</p>
                <p className="text-xs">
                  Upload a Python project on the Reviews page to run Bandit SAST and secret scanning.
                </p>
              </div>
            ) : (
              <div className="divide-y divide-border">
                {findings.map((f) => (
                  <div key={f.id} className="py-3 flex items-center justify-between gap-4">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant={f.severity === "critical" ? "critical" : f.severity === "high" ? "high" : "medium"}>
                          {f.severity.toUpperCase()}
                        </Badge>
                        {f.cwe_id ? <Badge variant="neutral">{f.cwe_id}</Badge> : null}
                        <span className="font-mono text-xs text-muted-foreground">
                          {f.file}:{f.start_line}
                        </span>
                      </div>
                      <p className="text-sm font-medium">{f.title}</p>
                      <p className="text-xs text-muted-foreground">
                        {f.owasp_category || f.category} · {Math.round(f.confidence * 100)}% confidence
                      </p>
                    </div>
                    <Link
                      href={`/reviews/detail?id=${encodeURIComponent(f.review_id)}`}
                      className="inline-flex items-center gap-1 text-xs text-primary hover:underline shrink-0"
                    >
                      Inspect
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
