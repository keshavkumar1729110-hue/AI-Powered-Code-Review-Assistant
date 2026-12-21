"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, FolderGit2, Plus, Search } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiClientError, RepositoryItem, sentinelApi } from "@/services/api";

export default function RepositoriesPage() {
  const [repos, setRepos] = useState<RepositoryItem[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [fullName, setFullName] = useState("");
  const [provider, setProvider] = useState("upload");
  const [branch, setBranch] = useState("main");
  const [language, setLanguage] = useState("python");
  const [submitting, setSubmitting] = useState(false);

  const loadRepos = useCallback(async (q?: string) => {
    setLoading(true);
    setError(null);
    try {
      const items = await sentinelApi.listRepositories(q);
      setRepos(items);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to load repositories.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRepos();
  }, [loadRepos]);

  const handleConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const created = await sentinelApi.connectRepository({
        provider,
        full_name: fullName,
        default_branch: branch,
        primary_language: language,
      });
      setFullName("");
      setSuccessMsg(`Connected '${created.full_name}' successfully.`);
      await loadRepos(search);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to connect repository.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppShell onOrgChanged={() => loadRepos(search)}>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Repositories</h1>
          <p className="text-sm text-muted-foreground">
            Register local Python projects or Git repositories under your organization workspace (Admin+ required to connect).
          </p>
        </div>

        {error ? (
          <div className="flex items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-red-400">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {successMsg ? (
          <div className="flex items-center gap-2 rounded-md border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-400">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{successMsg}</span>
          </div>
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle>Connect Repository</CardTitle>
            <CardDescription>
              Register local Python upload projects or connect a GitHub repository for automated pull request reviews.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleConnect} className="grid gap-3 sm:grid-cols-5">
              <Input
                className="sm:col-span-2"
                required
                placeholder="org/python-service"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                className="h-9 rounded-md border border-border bg-background px-3 text-sm"
              >
                <option value="upload">Local Upload</option>
                <option value="github">GitHub PR Webhook</option>
              </select>
              <Input
                placeholder="main"
                value={branch}
                onChange={(e) => setBranch(e.target.value)}
              />
              <Button type="submit" disabled={submitting}>
                <Plus className="h-4 w-4" />
                {submitting ? "Connecting..." : "Connect"}
              </Button>
            </form>
            <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
              <span>Primary Language:</span>
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                className="rounded border border-border bg-background px-2 py-0.5 text-xs"
              >
                <option value="python">Python</option>
                <option value="typescript">TypeScript</option>
              </select>
            </div>
            <div className="mt-3 rounded-md border border-border bg-muted/30 p-3 text-xs text-muted-foreground space-y-1">
              <p className="font-semibold text-foreground">GitHub Webhook Integration</p>
              <p>
                Connect your repository using <span className="font-mono">owner/repo</span>, then configure your GitHub App/Repo Webhook to send <span className="font-mono">pull_request</span> and <span className="font-mono">issue_comment</span> events to <span className="font-mono">POST /api/v1/webhooks/github</span> signed with <span className="font-mono">GITHUB_WEBHOOK_SECRET</span>. PR comments are only published after explicit reviewer approval.
              </p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle>Connected Projects</CardTitle>
              <CardDescription>{repos.length} repositories in active organization</CardDescription>
            </div>
            <div className="flex items-center gap-2">
              <div className="relative">
                <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-2.5" />
                <Input
                  className="pl-8 w-56"
                  placeholder="Search repositories..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
              <Button variant="outline" size="sm" onClick={() => loadRepos(search)}>
                Filter
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-32 w-full" />
            ) : repos.length === 0 ? (
              <div className="py-10 text-center space-y-2 text-muted-foreground">
                <FolderGit2 className="h-8 w-8 mx-auto" />
                <p className="text-sm font-medium text-foreground">No repositories found</p>
                <p className="text-xs">Use the form above to register your first repository.</p>
              </div>
            ) : (
              <div className="divide-y divide-border">
                {repos.map((repo) => (
                  <div key={repo.id} className="py-3 flex items-center justify-between gap-4">
                    <div>
                      <p className="font-mono text-sm font-medium">{repo.full_name}</p>
                      <p className="text-xs text-muted-foreground">
                        Provider: {repo.provider} · Language: {repo.primary_language} · Branch:{" "}
                        <span className="font-mono">{repo.default_branch}</span>
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge variant={repo.open_high_risk_count > 0 ? "high" : "neutral"}>
                        {repo.open_high_risk_count} critical/high
                      </Badge>
                      <Badge variant="success">Active</Badge>
                    </div>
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
