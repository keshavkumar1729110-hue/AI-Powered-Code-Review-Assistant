"""Organization and repository engineering intelligence analytics (Engine 12)."""

import math
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import OrgContext, require_org_role
from backend.core.errors import success_response
from backend.db.models import (
    Finding,
    FindingStatus,
    FixVerificationStatus,
    OrgRole,
    Repository,
    Review,
    ReviewStatus,
    Severity,
    SuggestedFix,
    VerificationStatus,
)
from backend.db.session import get_db

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _percentile(sorted_vals: list[int], pct: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    idx = (len(sorted_vals) - 1) * pct
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return float(sorted_vals[lo])
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 2)


@router.get("/overview")
def analytics_overview(
    repo_id: uuid.UUID | None = Query(default=None),
    window_days: int = Query(default=30, ge=1, le=365),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    since = datetime.now(UTC) - timedelta(days=window_days)

    repo_filters = [Repository.organization_id == ctx.organization.id]
    review_filters = [
        Review.organization_id == ctx.organization.id,
        Review.started_at >= since,
    ]
    finding_filters = [
        Finding.organization_id == ctx.organization.id,
        Finding.created_at >= since,
    ]

    if repo_id is not None:
        repo_filters.append(Repository.id == repo_id)
        review_filters.append(Review.repository_id == repo_id)
        finding_filters.append(Finding.repository_id == repo_id)

    total_repositories = db.execute(select(func.count(Repository.id)).where(*repo_filters)).scalar_one()

    reviews_rows = db.execute(
        select(Review, Repository.full_name)
        .join(Repository, Review.repository_id == Repository.id)
        .where(*review_filters)
        .order_by(Review.started_at.desc())
    ).all()

    total_reviews = len(reviews_rows)
    completed_reviews = sum(1 for r, _ in reviews_rows if r.status == ReviewStatus.COMPLETED)
    failed_reviews = sum(1 for r, _ in reviews_rows if r.status == ReviewStatus.FAILED)

    latencies = sorted(r.latency_ms for r, _ in reviews_rows if r.latency_ms is not None)
    quality_scores = [r.quality_score for r, _ in reviews_rows if r.quality_score is not None]

    avg_latency_ms = round(sum(latencies) / len(latencies), 2) if latencies else None
    avg_quality_score = round(sum(quality_scores) / len(quality_scores), 2) if quality_scores else None

    findings_list = db.execute(select(Finding).where(*finding_filters)).scalars().all()
    total_findings = len(findings_list)

    open_high_risk = sum(
        1
        for f in findings_list
        if f.status == FindingStatus.OPEN and f.severity in {Severity.CRITICAL, Severity.HIGH}
    )
    security_findings = [
        f
        for f in findings_list
        if f.category in {"security", "secret_exposure"} or f.cwe_id is not None
    ]
    open_security_issues = sum(
        1 for f in security_findings if f.status == FindingStatus.OPEN
    )
    verified_fixes_findings = sum(
        1 for f in findings_list if f.verification_status == VerificationStatus.FIX_VERIFIED
    )

    severity_breakdown = {sev.value: 0 for sev in Severity}
    verification_breakdown = {vs.value: 0 for vs in VerificationStatus}
    category_breakdown: dict[str, int] = defaultdict(int)
    cwe_counts: dict[str, int] = defaultdict(int)
    findings_per_review: dict[uuid.UUID, int] = defaultdict(int)

    for f in findings_list:
        severity_breakdown[f.severity.value] += 1
        verification_breakdown[f.verification_status.value] += 1
        category_breakdown[f.category] += 1
        if f.cwe_id:
            cwe_counts[f.cwe_id] += 1
        findings_per_review[f.review_id] += 1

    # Fix acceptance & verification metrics scoped by repo_id when supplied
    fix_stmt = (
        select(SuggestedFix)
        .join(Finding, SuggestedFix.finding_id == Finding.id)
        .where(
            SuggestedFix.organization_id == ctx.organization.id,
            SuggestedFix.created_at >= since,
        )
    )
    if repo_id is not None:
        fix_stmt = fix_stmt.where(Finding.repository_id == repo_id)
    fixes_list = db.execute(fix_stmt).scalars().all()

    total_fixes = len(fixes_list)
    approved_fixes = sum(1 for fx in fixes_list if fx.approved_at is not None)
    rejected_fixes = sum(
        1
        for fx in fixes_list
        if fx.approved_at is None and fx.verification_status == FixVerificationStatus.SKIPPED
    )
    passed_fixes = sum(
        1 for fx in fixes_list if fx.verification_status == FixVerificationStatus.PASSED
    )
    failed_fixes = sum(
        1 for fx in fixes_list if fx.verification_status == FixVerificationStatus.FAILED
    )
    pending_fixes = sum(
        1 for fx in fixes_list if fx.verification_status == FixVerificationStatus.PENDING
    )

    fix_acceptance_rate = round(approved_fixes / total_fixes, 4) if total_fixes else 0.0
    fix_verification_rate = round(passed_fixes / total_fixes, 4) if total_fixes else 0.0

    # Daily time-series trends (quality score, processing time, review volume)
    daily_buckets: dict[str, dict] = {}
    for rev, _repo_name in reviews_rows:
        day_key = rev.started_at.date().isoformat()
        bucket = daily_buckets.setdefault(
            day_key,
            {"reviews_count": 0, "scores": [], "latencies": [], "findings_count": 0},
        )
        bucket["reviews_count"] += 1
        if rev.quality_score is not None:
            bucket["scores"].append(rev.quality_score)
        if rev.latency_ms is not None:
            bucket["latencies"].append(rev.latency_ms)
        bucket["findings_count"] += findings_per_review.get(rev.id, 0)

    trends = [
        {
            "date": day,
            "reviews_count": b["reviews_count"],
            "findings_count": b["findings_count"],
            "avg_quality_score": round(sum(b["scores"]) / len(b["scores"]), 2) if b["scores"] else None,
            "avg_latency_ms": round(sum(b["latencies"]) / len(b["latencies"]), 2)
            if b["latencies"]
            else None,
        }
        for day, b in sorted(daily_buckets.items())
    ]

    review_history = [
        {
            "id": str(rev.id),
            "repository_id": str(rev.repository_id),
            "repository_name": repo_name,
            "source_type": rev.source_type.value,
            "status": rev.status.value,
            "quality_score": rev.quality_score,
            "latency_ms": rev.latency_ms,
            "findings_count": findings_per_review.get(rev.id, 0),
            "started_at": rev.started_at.isoformat(),
            "completed_at": rev.completed_at.isoformat() if rev.completed_at else None,
        }
        for rev, repo_name in reviews_rows[:15]
    ]

    top_cwes = [
        {"cwe_id": cwe, "count": cnt}
        for cwe, cnt in sorted(cwe_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
    ]

    return success_response(
        {
            "window_days": window_days,
            "total_repositories": total_repositories,
            "total_reviews": total_reviews,
            "completed_reviews": completed_reviews,
            "failed_reviews": failed_reviews,
            "total_findings": total_findings,
            "open_high_risk_issues": open_high_risk,
            "security_issues_count": len(security_findings),
            "open_security_issues": open_security_issues,
            "verified_fixes": verified_fixes_findings,
            "fix_acceptance_rate": fix_acceptance_rate,
            "fix_verification_rate": fix_verification_rate,
            "avg_processing_ms": avg_latency_ms,
            "avg_quality_score": avg_quality_score,
            "findings_by_severity": severity_breakdown,
            "findings_by_category": dict(sorted(category_breakdown.items())),
            "findings_by_verification_status": verification_breakdown,
            "top_cwe_categories": top_cwes,
            "fix_metrics": {
                "total_fixes": total_fixes,
                "approved_fixes": approved_fixes,
                "rejected_fixes": rejected_fixes,
                "passed_fixes": passed_fixes,
                "failed_fixes": failed_fixes,
                "pending_fixes": pending_fixes,
                "acceptance_rate": fix_acceptance_rate,
                "verification_rate": fix_verification_rate,
            },
            "latency_metrics": {
                "avg_ms": avg_latency_ms,
                "min_ms": min(latencies) if latencies else None,
                "max_ms": max(latencies) if latencies else None,
                "p50_ms": _percentile(latencies, 0.50),
                "p95_ms": _percentile(latencies, 0.95),
            },
            "trends": trends,
            "review_history": review_history,
        }
    )
