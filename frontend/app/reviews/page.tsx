"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowRight,
  FileCode2,
  GitPullRequest,
  RefreshCw,
  Upload,
} from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiClientError, RepositoryItem, ReviewItem, sentinelApi } from "@/services/api";

export default function ReviewsPage() {
  const router = useRouter();
  const [reviews, setReviews] = useState<ReviewItem[]>([]);
  const [repos, setRepos] = useState<RepositoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState("");
  const [projectName, setProjectName] = useState("");
  const [uploading, setUploading] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [revList, repoList] = await Promise.all([
        sentinelApi.listReviews(),
        sentinelApi.listRepositories(),
      ]);
      setReviews(revList);
      setRepos(repoList);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to load reviews.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleUploadSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedFiles.length === 0) {
      setError("Please select at least one .zip archive or .py source file.");
      return;
    }
    setUploading(true);
    setError(null);
    try {
      const result = await sentinelApi.submitPythonReview(selectedFiles, {
        repositoryId: selectedRepoId || undefined,
        projectName: !selectedRepoId && projectName ? projectName : undefined,
      });
      router.push(`/reviews/detail?id=${encodeURIComponent(result.review_id)}`);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to submit Python review.");
      setUploading(false);
    }
  };

  return (
    <AppShell onOrgChanged={loadData}>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Python Code Reviews</h1>
            <p className="text-sm text-muted-foreground">
              Upload a Python project (.zip or .py files) to run AST syntax parsing, Ruff static analysis, Bandit SAST, and secret scanning.
            </p>
          </div>
          <Button variant="outline" size="sm" onClick={loadData} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        </div>

        {error ? (
          <div className="flex items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-red-400">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Upload className="h-4 w-4 text-primary" />
              Analyze Python Project
            </CardTitle>
            <CardDescription>
              Uploaded source code is treated as untrusted, checked for zip-slip traversal, and scanned statically without execution.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleUploadSubmit} className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-muted-foreground">
                    Target Repository (Optional)
                  </label>
                  <select
                    value={selectedRepoId}
                    onChange={(e) => setSelectedRepoId(e.target.value)}
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  >
                    <option value="">Create or match by project name</option>
                    {repos.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.full_name} ({r.provider})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-muted-foreground">
                    Project Name (when creating new)
                  </label>
                  <Input
                    disabled={Boolean(selectedRepoId)}
                    placeholder="e.g. billing-service"
                    value={projectName}
                    onChange={(e) => setProjectName(e.target.value)}
                  />
                </div>
              </div>

              <div className="rounded-lg border border-dashed border-border p-5 space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                  <div className="flex items-center gap-2 text-sm">
                    <FileCode2 className="h-5 w-5 text-primary" />
                    <div>
                      <p className="font-medium">Select Python .zip archive or .py files</p>
                      <p className="text-xs text-muted-foreground">
                        {selectedFiles.length > 0
                          ? `${selectedFiles.length} file(s) selected: ${selectedFiles
                              .map((f) => f.name)
                              .join(", ")}`
                          : "Supports .zip archives or multiple .py modules"}
                      </p>
                    </div>
                  </div>
                  <input
                    type="file"
                    multiple
                    accept=".zip,.py"
                    onChange={(e) => setSelectedFiles(Array.from(e.target.files || []))}
                    className="text-xs file:mr-3 file:rounded-md file:border file:border-border file:bg-muted file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-foreground hover:file:bg-muted/80"
                  />
                </div>
              </div>

              <div className="flex justify-end">
                <Button type="submit" disabled={uploading || selectedFiles.length === 0}>
                  <Upload className="h-4 w-4" />
                  {uploading ? "Uploading & Starting Review..." : "Run Python Analysis"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Review History</CardTitle>
            <CardDescription>{reviews.length} reviews in active organization</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-32 w-full" />
            ) : reviews.length === 0 ? (
              <div className="py-10 text-center space-y-2 text-muted-foreground">
                <GitPullRequest className="h-8 w-8 mx-auto" />
                <p className="text-sm font-medium text-foreground">No code reviews recorded yet</p>
                <p className="text-xs">Upload a Python project above to run your first review.</p>
              </div>
            ) : (
              <div className="divide-y divide-border">
                {reviews.map((rev) => (
                  <Link
                    key={rev.id}
                    href={`/reviews/detail?id=${encodeURIComponent(rev.id)}`}
                    className="py-3 flex items-center justify-between gap-4 hover:bg-muted/40 px-2 rounded-md transition-colors"
                  >
                    <div>
                      <p className="font-mono text-sm font-medium">{rev.repository_name}</p>
                      <p className="text-xs text-muted-foreground">
                        {rev.source_type} · {rev.findings_count} findings ·{" "}
                        {rev.quality_score !== null ? `Score ${rev.quality_score}/100` : "Scoring..."} ·{" "}
                        {rev.latency_ms ? `${rev.latency_ms}ms` : "running"}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge variant={rev.status === "completed" ? "success" : "default"}>
                        {rev.status}
                      </Badge>
                      <ArrowRight className="h-4 w-4 text-muted-foreground" />
                    </div>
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
