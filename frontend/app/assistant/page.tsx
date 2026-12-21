"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AlertCircle, Bot, FileCode2, Send, Sparkles } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  ApiClientError,
  AssistantCitation,
  FindingItem,
  ReviewFilePayload,
  ReviewItem,
  sentinelApi,
} from "@/services/api";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  citations?: AssistantCitation[];
  mode?: string;
  truncated?: boolean;
}

const QUICK_PROMPTS = [
  "Explain the highest-risk finding and its root cause.",
  "Summarize security vulnerabilities and CWE impacts.",
  "What edge cases or untested branches should we cover?",
];

function AssistantWorkspace() {
  const searchParams = useSearchParams();
  const initialReviewId = searchParams.get("reviewId") || "";

  const [reviews, setReviews] = useState<ReviewItem[]>([]);
  const [selectedReviewId, setSelectedReviewId] = useState(initialReviewId);
  const [findings, setFindings] = useState<FindingItem[]>([]);
  const [selectedFindingId, setSelectedFindingId] = useState("");

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [activeFile, setActiveFile] = useState<ReviewFilePayload | null>(null);
  const [highlightRange, setHighlightRange] = useState<{ start: number; end: number } | null>(null);

  const loadReviews = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await sentinelApi.listReviews();
      setReviews(list);
      const pick = initialReviewId || list[0]?.id || "";
      setSelectedReviewId(pick);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to load reviews.");
    } finally {
      setLoading(false);
    }
  }, [initialReviewId]);

  useEffect(() => {
    loadReviews();
  }, [loadReviews]);

  useEffect(() => {
    if (!selectedReviewId) {
      setFindings([]);
      setActiveFile(null);
      return;
    }
    sentinelApi
      .getReview(selectedReviewId)
      .then((detail) => {
        setFindings(detail.findings);
        if (detail.changed_files[0]) {
          sentinelApi
            .getReviewFile(selectedReviewId, detail.changed_files[0].file_path)
            .then(setActiveFile)
            .catch(() => setActiveFile(null));
        }
      })
      .catch(() => setFindings([]));
  }, [selectedReviewId]);

  const openCitation = async (cite: AssistantCitation) => {
    if (!selectedReviewId) return;
    try {
      const fileData = await sentinelApi.getReviewFile(selectedReviewId, cite.file);
      setActiveFile(fileData);
      setHighlightRange({ start: cite.start_line, end: cite.end_line });
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Could not open cited file.");
    }
  };

  const sendMessage = async (promptText?: string) => {
    const text = (promptText ?? input).trim();
    if (!text || !selectedReviewId) return;

    const nextHistory = [...messages, { role: "user" as const, content: text }];
    setMessages(nextHistory);
    if (!promptText) setInput("");
    setSending(true);
    setError(null);

    try {
      const resp = await sentinelApi.assistantChat({
        review_id: selectedReviewId,
        finding_id: selectedFindingId || undefined,
        message: text,
        history: messages.map((m) => ({ role: m.role, content: m.content })),
      });
      setMessages([
        ...nextHistory,
        {
          role: "assistant",
          content: resp.answer,
          citations: resp.citations,
          mode: resp.mode,
          truncated: resp.truncated,
        },
      ]);
      if (resp.citations[0]) {
        await openCitation(resp.citations[0]);
      }
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Assistant request failed.");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <Bot className="h-6 w-6 text-primary" />
            AI Developer Assistant
          </h1>
          <p className="text-sm text-muted-foreground">
            Contextual Q&A grounded in AST symbols, verified findings, and exact file/line citations.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select Review"
            value={selectedReviewId}
            onChange={(e) => setSelectedReviewId(e.target.value)}
            className="h-9 rounded-md border border-border bg-background px-3 text-xs"
          >
            {reviews.length === 0 ? <option value="">No reviews available</option> : null}
            {reviews.map((r) => (
              <option key={r.id} value={r.id}>
                {r.repository_name} ({r.findings_count} findings)
              </option>
            ))}
          </select>

          <select
            aria-label="Focus Finding"
            value={selectedFindingId}
            onChange={(e) => setSelectedFindingId(e.target.value)}
            className="h-9 rounded-md border border-border bg-background px-3 text-xs max-w-xs"
          >
            <option value="">All review findings</option>
            {findings.map((f) => (
              <option key={f.id} value={f.id}>
                {f.code}: {f.title.slice(0, 48)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {error ? (
        <div className="flex items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-red-400">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      ) : null}

      {loading ? (
        <Skeleton className="h-96 w-full" />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {/* Left: Chat */}
          <Card className="flex flex-col h-[620px]">
            <CardHeader className="pb-3 border-b border-border">
              <CardTitle className="text-sm">Contextual Code Chat</CardTitle>
              <CardDescription className="flex flex-wrap gap-1.5 pt-1">
                {QUICK_PROMPTS.map((qp) => (
                  <button
                    key={qp}
                    type="button"
                    disabled={!selectedReviewId || sending}
                    onClick={() => sendMessage(qp)}
                    className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/50 px-2 py-1 text-[11px] text-foreground hover:bg-muted disabled:opacity-50"
                  >
                    <Sparkles className="h-3 w-3 text-primary" />
                    {qp}
                  </button>
                ))}
              </CardDescription>
            </CardHeader>

            <CardContent className="flex-1 overflow-y-auto p-4 space-y-4">
              {messages.length === 0 ? (
                <p className="text-xs text-muted-foreground text-center py-12">
                  Ask a question about bugs, security risks, or architecture in this project. Click any citation chip to highlight exact source lines on the right.
                </p>
              ) : (
                messages.map((msg, i) => (
                  <div
                    key={i}
                    className={`rounded-lg p-3 text-xs space-y-2 ${
                      msg.role === "user"
                        ? "bg-primary/15 border border-primary/30 ml-8"
                        : "bg-muted/50 border border-border mr-4"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold uppercase text-[10px] text-muted-foreground">
                        {msg.role}
                      </span>
                      {msg.mode ? (
                        <Badge variant="neutral" className="text-[10px] font-mono">
                          {msg.mode}
                        </Badge>
                      ) : null}
                    </div>
                    <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-foreground">
                      {msg.content}
                    </pre>
                    {msg.citations && msg.citations.length > 0 ? (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {msg.citations.map((cite, ci) => (
                          <button
                            key={ci}
                            type="button"
                            onClick={() => openCitation(cite)}
                            className="inline-flex items-center gap-1 rounded border border-primary/40 bg-primary/10 px-2 py-0.5 font-mono text-[11px] text-primary hover:bg-primary/20"
                          >
                            <FileCode2 className="h-3 w-3" />
                            {cite.file}:{cite.start_line}
                            {cite.end_line !== cite.start_line ? `-${cite.end_line}` : ""}
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ))
              )}
            </CardContent>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendMessage();
              }}
              className="border-t border-border p-3 flex gap-2"
            >
              <Input
                placeholder={
                  selectedReviewId
                    ? "Ask about a file, function, or vulnerability..."
                    : "Upload a review first..."
                }
                disabled={!selectedReviewId || sending}
                value={input}
                onChange={(e) => setInput(e.target.value)}
              />
              <Button type="submit" disabled={!selectedReviewId || sending || !input.trim()}>
                <Send className="h-4 w-4" />
              </Button>
            </form>
          </Card>

          {/* Right: Live Referenced Code Viewer */}
          <Card className="flex flex-col h-[620px]">
            <CardHeader className="pb-3 border-b border-border">
              <CardTitle className="text-sm font-mono flex items-center justify-between">
                <span>{activeFile ? activeFile.file_path : "Source Code Viewer"}</span>
                {highlightRange ? (
                  <Badge variant="default">
                    Lines {highlightRange.start}–{highlightRange.end}
                  </Badge>
                ) : null}
              </CardTitle>
              <CardDescription>
                Secrets are automatically redacted before display.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex-1 overflow-auto p-0 bg-[#080C14]">
              {activeFile ? (
                <div className="py-2 font-mono text-xs">
                  {activeFile.content.split(/\r?\n/).map((line, idx) => {
                    const lineNo = idx + 1;
                    const highlighted =
                      highlightRange !== null &&
                      lineNo >= highlightRange.start &&
                      lineNo <= highlightRange.end;
                    return (
                      <div
                        key={lineNo}
                        className={`flex px-3 py-0.5 ${
                          highlighted
                            ? "bg-primary/20 border-l-2 border-primary text-slate-100"
                            : "text-slate-300"
                        }`}
                      >
                        <span className="w-10 shrink-0 select-none text-slate-500 text-right pr-3">
                          {lineNo}
                        </span>
                        <span className="whitespace-pre">{line || " "}</span>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="p-8 text-center text-xs text-slate-400">
                  Select a reviewed project or click a citation chip to inspect source lines.
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}

export default function AssistantPage() {
  return (
    <AppShell>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <AssistantWorkspace />
      </Suspense>
    </AppShell>
  );
}
