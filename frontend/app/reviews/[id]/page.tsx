import React from "react";

import { ReviewDetailView } from "@/components/review-detail-view";

export function generateStaticParams() {
  return [{ id: "_" }];
}

export default async function ReviewDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ReviewDetailView reviewId={id} />;
}
