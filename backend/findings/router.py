"""Findings browsing and forensic detail endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import OrgContext, require_org_role
from backend.core.errors import NotFoundError, success_response
from backend.db.models import (
    Evidence,
    Finding,
    FindingStatus,
    OrgRole,
    Severity,
    SuggestedFix,
    TestRun,
    VerificationStatus,
)
from backend.db.session import get_db
from engines.redaction import redact_secrets_in_text

router = APIRouter(prefix="/findings", tags=["findings"])


def serialize_finding(
    finding: Finding,
    evidence_rows: list[Evidence],
    fix_rows: list[SuggestedFix] | None = None,
    test_rows: list[TestRun] | None = None,
) -> dict:
    payload = {
        "id": str(finding.id),
        "review_id": str(finding.review_id),
        "repository_id": str(finding.repository_id),
        "code": finding.code,
        "engine": finding.engine_name,
        "category": finding.category,
        "title": finding.title,
        "severity": finding.severity.value,
        "confidence": finding.confidence,
        "verification_status": finding.verification_status.value,
        "file": finding.file_path,
        "start_line": finding.start_line,
        "end_line": finding.end_line,
        "description": finding.description,
        "impact": finding.impact,
        "cwe_id": finding.cwe_id,
        "owasp_category": finding.owasp_category,
        "fingerprint_hash": finding.fingerprint_hash,
        "status": finding.status.value,
        "created_at": finding.created_at.isoformat(),
        "evidence": [
            {
                "id": str(ev.id),
                "source": ev.source_type.value,
                "summary": ev.summary,
                "code_snippet": ev.code_snippet,
                "metadata": ev.metadata_json,
            }
            for ev in evidence_rows
        ],
    }
    if fix_rows is not None:
        payload["suggested_fixes"] = [
            {
                "id": str(fx.id),
                "diff_patch": redact_secrets_in_text(fx.diff_patch),
                "explanation": fx.explanation,
                "generated_test_code": fx.generated_test_code,
                "verification_status": fx.verification_status.value,
                "is_approved": fx.approved_at is not None,
                "approved_at": fx.approved_at.isoformat() if fx.approved_at else None,
            }
            for fx in fix_rows
        ]
    if test_rows is not None:
        payload["test_runs"] = [
            {
                "id": str(tr.id),
                "run_type": tr.run_type.value,
                "exit_code": tr.exit_code,
                "passed_count": tr.passed_count,
                "failed_count": tr.failed_count,
                "duration_ms": tr.duration_ms,
            }
            for tr in test_rows
        ]
    return payload


@router.get("")
def list_findings(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    category: str | None = Query(default=None),
    severity: Severity | None = Query(default=None),
    verification_status: VerificationStatus | None = Query(default=None),
    finding_status: FindingStatus | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    filters = [Finding.organization_id == ctx.organization.id]
    if category:
        filters.append(Finding.category == category)
    if severity:
        filters.append(Finding.severity == severity)
    if verification_status:
        filters.append(Finding.verification_status == verification_status)
    if finding_status:
        filters.append(Finding.status == finding_status)

    total = db.execute(select(func.count(Finding.id)).where(*filters)).scalar_one()
    findings = (
        db.execute(
            select(Finding)
            .where(*filters)
            .order_by(Finding.created_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        .scalars()
        .all()
    )

    items = []
    for f in findings:
        ev_rows = (
            db.execute(
                select(Evidence).where(
                    Evidence.finding_id == f.id,
                    Evidence.organization_id == ctx.organization.id,
                )
            )
            .scalars()
            .all()
        )
        items.append(serialize_finding(f, ev_rows))

    return success_response(items, pagination={"page": page, "limit": limit, "total": total})


@router.get("/{finding_id}")
def get_finding(
    finding_id: uuid.UUID,
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    finding = db.execute(
        select(Finding).where(
            Finding.id == finding_id,
            Finding.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if finding is None:
        raise NotFoundError("Finding not found.")

    evidence_rows = (
        db.execute(
            select(Evidence)
            .where(Evidence.finding_id == finding.id, Evidence.organization_id == ctx.organization.id)
            .order_by(Evidence.created_at.asc())
        )
        .scalars()
        .all()
    )
    fix_rows = (
        db.execute(
            select(SuggestedFix).where(
                SuggestedFix.finding_id == finding.id,
                SuggestedFix.organization_id == ctx.organization.id,
            )
        )
        .scalars()
        .all()
    )
    fix_ids = [fx.id for fx in fix_rows]
    test_rows = []
    if fix_ids:
        test_rows = (
            db.execute(
                select(TestRun).where(
                    TestRun.suggested_fix_id.in_(fix_ids),
                    TestRun.organization_id == ctx.organization.id,
                )
            )
            .scalars()
            .all()
        )

    return success_response(serialize_finding(finding, evidence_rows, fix_rows, test_rows))
