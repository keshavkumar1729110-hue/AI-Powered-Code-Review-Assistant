"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Background,
  Controls,
  Edge,
  MarkerType,
  Node,
  ReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { AlertCircle, AlertTriangle, GitBranch, Workflow } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiClientError, ReviewItem, sentinelApi, VisualizerPayload } from "@/services/api";

type ViewTab = "call_graph" | "dependencies" | "cfg" | "data_flow";

const SEVERITY_BORDER: Record<string, string> = {
  critical: "#F43F5E",
  high: "#EF4444",
  medium: "#F59E0B",
  low: "#64748B",
  info: "#3B82F6",
};

function VisualizerWorkspace() {
  const searchParams = useSearchParams();
  const initialReviewId = searchParams.get("reviewId") || "";

  const [reviews, setReviews] = useState<ReviewItem[]>([]);
  const [selectedReviewId, setSelectedReviewId] = useState(initialReviewId);
  const [viz, setViz] = useState<VisualizerPayload | null>(null);
  const [tab, setTab] = useState<ViewTab>("call_graph");
  const [pathMode, setPathMode] = useState<"failure" | "verified">("failure");
  const [selectedNodeInfo, setSelectedNodeInfo] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadViz = useCallback(
    async (revId: string, filePath?: string, fnName?: string) => {
      if (!revId) return;
      setLoading(true);
      setError(null);
      try {
        const data = await sentinelApi.getReviewVisualizer(revId, {
          file_path: filePath,
          function_name: fnName,
        });
        setViz(data);
      } catch (err) {
        setError(err instanceof ApiClientError ? err.message : "Failed to load visualizer graph.");
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    sentinelApi
      .listReviews()
      .then((list) => {
        setReviews(list);
        const pick = initialReviewId || list[0]?.id || "";
        setSelectedReviewId(pick);
        if (pick) {
          loadViz(pick);
        } else {
          setLoading(false);
        }
      })
      .catch((err) => {
        setError(err instanceof ApiClientError ? err.message : "Failed to load reviews.");
        setLoading(false);
      });
  }, [initialReviewId, loadViz]);

  const { flowNodes, flowEdges } = useMemo(() => {
    if (!viz) return { flowNodes: [] as Node[], flowEdges: [] as Edge[] };

    if (tab === "call_graph") {
      const nodes: Node[] = viz.call_graph.nodes.map((n, i) => ({
        id: n.id,
        position: { x: (i % 3) * 260 + 30, y: Math.floor(i / 3) * 120 + 30 },
        data: {
          label: `${n.name}()\n${n.file_path}:${n.start_line}${
            n.findings_count > 0 ? ` · ${n.findings_count} finding(s)` : ""
          }`,
        },
        style: {
          background: "#0E1525",
          color: "#E2E8F0",
          border: `1.5px solid ${n.max_severity ? SEVERITY_BORDER[n.max_severity] || "#3B82F6" : "#1E2A45"}`,
          borderRadius: 8,
          fontSize: 11,
          fontFamily: "var(--font-jetbrains-mono)",
          whiteSpace: "pre-line",
          width: 220,
        },
      }));
      const edges: Edge[] = viz.call_graph.edges.map((e, i) => ({
        id: `call-${i}`,
        source: e.source,
        target: e.target,
        label: `L${e.line}`,
        animated: true,
        markerEnd: { type: MarkerType.ArrowClosed, color: "#3B82F6" },
        style: { stroke: "#3B82F6" },
      }));
      return { flowNodes: nodes, flowEdges: edges };
    }

    if (tab === "dependencies") {
      const nodes: Node[] = viz.dependency_graph.nodes.map((n, i) => ({
        id: n.id,
        position: { x: (i % 3) * 250 + 40, y: Math.floor(i / 3) * 110 + 40 },
        data: {
          label: `${n.label}${n.findings_count > 0 ? `\n(${n.findings_count} findings)` : ""}`,
        },
        style: {
          background: "#0E1525",
          color: "#E2E8F0",
          border: `1.5px solid ${n.max_severity ? SEVERITY_BORDER[n.max_severity] || "#3B82F6" : "#1E2A45"}`,
          borderRadius: 8,
          fontSize: 11,
          fontFamily: "var(--font-jetbrains-mono)",
          whiteSpace: "pre-line",
          width: 210,
        },
      }));
      const edges: Edge[] = viz.dependency_graph.edges.map((e, i) => ({
        id: `dep-${i}`,
        source: e.source,
        target: e.target,
        label: "imports",
        animated: viz.dependency_graph.circular_dependencies.length > 0,
        markerEnd: { type: MarkerType.ArrowClosed, color: "#60A5FA" },
        style: { stroke: "#60A5FA" },
      }));
      return { flowNodes: nodes, flowEdges: edges };
    }

    if (tab === "cfg" && viz.cfg) {
      const failureSet = new Set(viz.cfg.failure_path_node_ids);
      const verifiedSet = new Set(viz.cfg.verified_path_node_ids);

      const nodes: Node[] = viz.cfg.nodes.map((n, i) => {
        const isFail = pathMode === "failure" && failureSet.has(n.id);
        const isVer = pathMode === "verified" && verifiedSet.has(n.id);
        const borderColor = isFail ? "#F43F5E" : isVer ? "#10B981" : "#1E2A45";
        return {
          id: n.id,
          position: { x: 180 + (n.kind === "branch" || n.kind === "except" ? 80 : 0), y: i * 95 + 20 },
          data: {
            label: `[L${n.start_line}] ${n.label}${
              n.findings.length > 0 ? `\n⚠ ${n.findings[0].code}` : ""
            }`,
          },
          style: {
            background: isFail ? "rgba(244,63,94,0.12)" : "#0E1525",
            color: "#E2E8F0",
            border: `1.5px solid ${borderColor}`,
            borderRadius: 8,
            fontSize: 11,
            fontFamily: "var(--font-jetbrains-mono)",
            whiteSpace: "pre-line",
            width: 280,
          },
        };
      });
      const edges: Edge[] = viz.cfg.edges.map((e, i) => ({
        id: `cfg-${i}`,
        source: e.source,
        target: e.target,
        label: `${e.label} (${e.kind})`,
        animated: e.kind === "conditional",
        markerEnd: { type: MarkerType.ArrowClosed, color: e.kind === "conditional" ? "#F59E0B" : "#3B82F6" },
        style: {
          stroke: e.kind === "conditional" ? "#F59E0B" : "#3B82F6",
          strokeDasharray: e.kind === "conditional" ? "5 4" : undefined,
        },
      }));
      return { flowNodes: nodes, flowEdges: edges };
    }

    return { flowNodes: [] as Node[], flowEdges: [] as Edge[] };
  }, [viz, tab, pathMode]);

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <Workflow className="h-6 w-6 text-primary" />
            Code Execution & Dependency Visualizer
          </h1>
          <p className="text-sm text-muted-foreground">
            Engine 11 interactive call graphs, module dependencies, static CFG branches, and intra-procedural data flow.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select Review"
            value={selectedReviewId}
            onChange={(e) => {
              setSelectedReviewId(e.target.value);
              loadViz(e.target.value);
            }}
            className="h-9 rounded-md border border-border bg-background px-3 text-xs"
          >
            {reviews.length === 0 ? <option value="">No reviews available</option> : null}
            {reviews.map((r) => (
              <option key={r.id} value={r.id}>
                {r.repository_name}
              </option>
            ))}
          </select>

          {viz && viz.functions.length > 0 ? (
            <select
              aria-label="Select Function"
              value={
                viz.selected_target
                  ? `${viz.selected_target.file_path}::${viz.selected_target.function_name}`
                  : ""
              }
              onChange={(e) => {
                const [fp, fn] = e.target.value.split("::");
                if (fp && fn) loadViz(selectedReviewId, fp, fn);
              }}
              className="h-9 rounded-md border border-border bg-background px-3 text-xs font-mono"
            >
              {viz.functions.map((fn) => (
                <option key={fn.id} value={fn.id}>
                  {fn.file_path}::{fn.name}()
                </option>
              ))}
            </select>
          ) : null}
        </div>
      </div>

      {error ? (
        <div className="flex items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-red-400">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {(
            [
              ["call_graph", "Call Graph"],
              ["dependencies", "Dependency Map"],
              ["cfg", "Control Flow & Execution Paths"],
              ["data_flow", "Data-Flow Trace"],
            ] as const
          ).map(([key, label]) => (
            <Button
              key={key}
              size="sm"
              variant={tab === key ? "default" : "outline"}
              onClick={() => setTab(key)}
            >
              {label}
            </Button>
          ))}
        </div>

        {tab === "cfg" ? (
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant={pathMode === "failure" ? "destructive" : "outline"}
              onClick={() => setPathMode("failure")}
            >
              Failure Path
            </Button>
            <Button
              size="sm"
              variant={pathMode === "verified" ? "default" : "outline"}
              onClick={() => setPathMode("verified")}
            >
              Verified Path
            </Button>
          </div>
        ) : null}
      </div>

      {viz && viz.dependency_graph.circular_dependencies.length > 0 && tab === "dependencies" ? (
        <div className="flex items-center gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-300">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>
            Circular dependency cycle detected:{" "}
            {viz.dependency_graph.circular_dependencies.map((c) => c.join(" → ")).join(" | ")}
          </span>
        </div>
      ) : null}

      {loading ? (
        <Skeleton className="h-[520px] w-full" />
      ) : !viz ? (
        <Card>
          <CardContent className="py-12 text-center text-xs text-muted-foreground">
            Upload and run a Python code review first to inspect interactive graphs.
          </CardContent>
        </Card>
      ) : tab === "data_flow" ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm flex items-center gap-2">
              <GitBranch className="h-4 w-4 text-primary" />
              Intra-Procedural Data-Flow Trace
            </CardTitle>
            <CardDescription>
              Scope: {viz.data_flow.scope || "intra_procedural_python_ast"} · Tracked variables:{" "}
              {viz.data_flow.defined_variables.join(", ") || "none"}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {viz.data_flow.edges.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                No intra-procedural variable-to-sink data-flow edges detected in the selected function.
              </p>
            ) : (
              <div className="divide-y divide-border text-xs font-mono">
                {viz.data_flow.edges.map((edge, idx) => (
                  <div key={idx} className="py-2.5 flex items-center justify-between gap-4">
                    <div>
                      <span className="text-primary">{edge.variable}</span> (L{edge.from_line}) →{" "}
                      <span className="text-foreground">{edge.target_variable}</span> (L{edge.to_line})
                    </div>
                    <Badge variant={edge.kind === "sink_flow" ? "high" : "neutral"}>
                      {edge.kind}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">
              {tab === "cfg" && viz.cfg
                ? `Control Flow Graph: ${viz.cfg.function_name}()`
                : tab === "dependencies"
                  ? "Module Dependency Graph"
                  : "Function Call Graph"}
            </CardTitle>
            <CardDescription>
              {tab === "cfg" && viz.cfg
                ? viz.cfg.note
                : "Click any node to inspect details. Animated/dashed edges indicate calls or conditional branches."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="h-[480px] w-full rounded-md border border-border bg-[#080C14]">
              <ReactFlow
                nodes={flowNodes}
                edges={flowEdges}
                fitView
                onNodeClick={(_evt, node) => setSelectedNodeInfo(String(node.data?.label || node.id))}
              >
                <Background color="#1E2A45" gap={18} />
                <Controls />
              </ReactFlow>
            </div>
            {selectedNodeInfo ? (
              <div className="rounded-md border border-border bg-muted/40 p-3 font-mono text-xs">
                Selected Node: {selectedNodeInfo}
              </div>
            ) : null}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export default function VisualizerPage() {
  return (
    <AppShell>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <VisualizerWorkspace />
      </Suspense>
    </AppShell>
  );
}
