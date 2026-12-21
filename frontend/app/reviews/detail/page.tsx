"use client";

import React, { Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { ReviewDetailView } from "@/components/review-detail-view";
import { Skeleton } from "@/components/ui/skeleton";

function ReviewDetailContent() {
  const params = useSearchParams();
  const reviewId = params.get("id")?.trim() || "";

  if (!reviewId) {
    return (
      <AppShell>
        <div className="space-y-3 py-8">
          <Link
            href="/reviews"
            className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Reviews
          </Link>
          <p className="text-sm text-muted-foreground">No review ID was specified.</p>
        </div>
      </AppShell>
    );
  }

  return <ReviewDetailView reviewId={reviewId} />;
}

export default function ReviewDetailQueryPage() {
  return (
    <Suspense
      fallback={
        <AppShell>
          <Skeleton className="h-48 w-full" />
        </AppShell>
      }
    >
      <ReviewDetailContent />
    </Suspense>
  );
}
