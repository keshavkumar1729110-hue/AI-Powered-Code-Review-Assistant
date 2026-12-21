"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, BookOpen, CheckCircle2, Plus, SlidersHorizontal } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiClientError, LearningItem, ReviewRuleItem, sentinelApi } from "@/services/api";

export default function RulesAndLearningsPage() {
  const [rules, setRules] = useState<ReviewRuleItem[]>([]);
  const [learnings, setLearnings] = useState<LearningItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [ruleType, setRuleType] = useState("natural_language_guideline");
  const [creating, setCreating] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [r, l] = await Promise.all([sentinelApi.listRules(), sentinelApi.listLearnings()]);
      setRules(r);
      setLearnings(l);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to load rules and learnings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await sentinelApi.createRule({
        name,
        description,
        rule_type: ruleType,
        rule_payload: { note: description },
      });
      setName("");
      setDescription("");
      setNotice(`Created custom rule '${created.name}'.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to create rule.");
    } finally {
      setCreating(false);
    }
  };

  const handleToggleRule = async (rule: ReviewRuleItem) => {
    try {
      await sentinelApi.toggleRule(rule.id, !rule.is_enabled);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to update rule.");
    }
  };

  const handleToggleLearning = async (lr: LearningItem) => {
    try {
      await sentinelApi.toggleLearning(lr.id, !lr.is_active);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to update learning.");
    }
  };

  return (
    <AppShell onOrgChanged={loadAll}>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <SlidersHorizontal className="h-6 w-6 text-primary" />
            Custom Review Rules & Repository Learnings
          </h1>
          <p className="text-sm text-muted-foreground">
            Configure organization quality gates, custom policies, and dismissal-driven learnings.
          </p>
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

        <Card>
          <CardHeader>
            <CardTitle>Create Review Rule / Quality Gate</CardTitle>
            <CardDescription>Requires Admin or Owner role in the active organization.</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateRule} className="grid gap-3 sm:grid-cols-4">
              <Input
                required
                placeholder="Rule name (e.g. No raw SQL)"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <select
                value={ruleType}
                onChange={(e) => setRuleType(e.target.value)}
                className="h-9 rounded-md border border-border bg-background px-3 text-sm"
              >
                <option value="natural_language_guideline">Guideline</option>
                <option value="quality_gate">Quality Gate</option>
                <option value="ast_policy">AST Policy</option>
                <option value="semgrep_yaml">Semgrep YAML</option>
              </select>
              <Input
                required
                placeholder="Rule guidance or threshold..."
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
              <Button type="submit" disabled={creating}>
                <Plus className="h-4 w-4" />
                {creating ? "Saving..." : "Add Rule"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Custom Rules ({rules.length})</CardTitle>
              <CardDescription>Enforced during repository and PR reviews</CardDescription>
            </CardHeader>
            <CardContent>
              {loading ? (
                <Skeleton className="h-32 w-full" />
              ) : rules.length === 0 ? (
                <p className="text-xs text-muted-foreground">No custom rules defined yet.</p>
              ) : (
                <div className="divide-y divide-border">
                  {rules.map((r) => (
                    <div key={r.id} className="py-3 flex items-center justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium">{r.name}</span>
                          <Badge variant="neutral">{r.rule_type}</Badge>
                        </div>
                        <p className="text-xs text-muted-foreground mt-0.5">{r.description}</p>
                      </div>
                      <Button
                        size="sm"
                        variant={r.is_enabled ? "default" : "outline"}
                        onClick={() => handleToggleRule(r)}
                      >
                        {r.is_enabled ? "Enabled" : "Disabled"}
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <BookOpen className="h-4 w-4 text-primary" />
                Repository Learnings ({learnings.length})
              </CardTitle>
              <CardDescription>
                Captured when reviewers mark findings as false positives with learning enabled
              </CardDescription>
            </CardHeader>
            <CardContent>
              {loading ? (
                <Skeleton className="h-32 w-full" />
              ) : learnings.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No dismissal-driven learnings recorded yet.
                </p>
              ) : (
                <div className="divide-y divide-border">
                  {learnings.map((lr) => (
                    <div key={lr.id} className="py-3 flex items-center justify-between gap-3">
                      <div>
                        <p className="text-xs font-mono font-medium">{lr.pattern_summary}</p>
                        <p className="text-xs text-muted-foreground mt-0.5">{lr.rule_guidance}</p>
                      </div>
                      <Button
                        size="sm"
                        variant={lr.is_active ? "default" : "outline"}
                        onClick={() => handleToggleLearning(lr)}
                      >
                        {lr.is_active ? "Active" : "Muted"}
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
