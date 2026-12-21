"use client";

import React, { Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowRight, Layers } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const MODULES: Record<string, { title: string; href: string; summary: string }> = {
  security: {
    title: "Security Center",
    href: "/security",
    summary:
      "OWASP Top 10 / CWE triage, Bandit & Semgrep SAST signals, secret redaction logs, and dependency audits.",
  },
  verification: {
    title: "Fix Assistant & Sandbox Verification",
    href: "/verification",
    summary:
      "Human-approved unified diff patches backed by isolated Docker (--network=none) pytest execution.",
  },
  assistant: {
    title: "AI Developer Assistant",
    href: "/assistant",
    summary:
      "Contextual code Q&A grounded in AST symbol lookup with mandatory file and line citations.",
  },
  visualizer: {
    title: "Code Execution Visualizer",
    href: "/visualizer",
    summary:
      "Interactive call graphs, dependency maps, and failure-path vs. verified-path visualizations.",
  },
};

function ModuleDirectoryContent() {
  const params = useSearchParams();
  const key = params.get("module") || "security";
  const info = MODULES[key] || MODULES.security;

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle className="flex items-center gap-2">
            <Layers className="h-5 w-5 text-primary" />
            {info.title}
          </CardTitle>
          <Badge variant="success">Active</Badge>
        </div>
        <CardDescription>
          Live Sentinel AI workspace module.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm text-muted-foreground">
        <p>{info.summary}</p>
        <Link href={info.href} className="inline-block">
          <Button size="sm">
            Open {info.title}
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </Link>
      </CardContent>
    </Card>
  );
}

export default function RoadmapPage() {
  return (
    <AppShell>
      <Suspense fallback={<div className="text-sm text-muted-foreground">Loading module info...</div>}>
        <ModuleDirectoryContent />
      </Suspense>
    </AppShell>
  );
}
