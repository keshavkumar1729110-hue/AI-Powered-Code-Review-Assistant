"""Fix Assistant endpoints: list, generate, approve, reject, and sandbox-verify proposed fixes."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import OrgContext, require_org_role
from backend.core.audit import record_audit_log
from backend.core.config import get_settings
from backend.core.errors import BadRequestError, NotFoundError, success_response
from backend.db.models import (
    Feedback,
    FeedbackAction,
    Finding,
    FindingStatus,
    FixVerificationStatus,
    OrgRole,
    Review,
    SuggestedFix,
    TestRun,
)
from backend.db.session import get_db
from backend.fixes.tasks import dispatch_fix_verification
from backend.reviews.celery_app import celery_app
from engines.redaction import redact_secrets_in_text
from engines.testing.fix_generator import generate_fix_for_finding

router = APIRouter(tags=["fixes"])


class RejectFixRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class VerifyFixRequest(BaseModel):
    run_regression_suite: bool = True


class GenerateMissingFixesRequest(BaseModel):
    review_id: uuid.UUID | None = None


def _serialize_fix(
    fix: SuggestedFix,
    finding: Finding | None = None,
    test_runs: list[TestRun] | None = None,
) -> dict:
    payload: dict = {
        "id": str(fix.id),
        "finding_id": str(fix.finding_id),
        "diff_patch": redact_secrets_in_text(fix.diff_patch),
        "explanation": fix.explanation,
        "generated_test_code": fix.generated_test_code,
        "verification_status": fix.verification_status.value,
        "is_approved": fix.approved_at is not None,
        "approved_by_user_id": str(fix.approved_by_user_id) if fix.approved_by_user_id else None,
        "approved_at": fix.approved_at.isoformat() if fix.approved_at else None,
        "created_at": fix.created_at.isoformat(),
    }
    if finding is not None:
        payload["finding"] = {
            "id": str(finding.id),
            "review_id": str(finding.review_id),
            "code": finding.code,
            "title": finding.title,
            "severity": finding.severity.value,
            "confidence": finding.confidence,
            "verification_status": finding.verification_status.value,
            "file": finding.file_path,
            "start_line": finding.start_line,
            "status": finding.status.value,
        }
    if test_runs is not None:
        payload["test_runs"] = [
            {
                "id": str(tr.id),
                "run_type": tr.run_type.value,
                "runner_image": tr.runner_image,
                "exit_code": tr.exit_code,
                "passed_count": tr.passed_count,
                "failed_count": tr.failed_count,
                "duration_ms": tr.duration_ms,
                "stdout_excerpt": tr.stdout_excerpt,
                "stderr_excerpt": tr.stderr_excerpt,
                "created_at": tr.created_at.isoformat(),
            }
            for tr in test_runs
        ]
    return payload


@router.get("/fixes")
def list_fixes(
    review_id: uuid.UUID | None = Query(default=None),
    finding_id: uuid.UUID | None = Query(default=None),
    verification_status: FixVerificationStatus | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    stmt = (
        select(SuggestedFix, Finding)
        .join(Finding, SuggestedFix.finding_id == Finding.id)
        .where(SuggestedFix.organization_id == ctx.organization.id)
    )
    if review_id is not None:
        stmt = stmt.where(Finding.review_id == review_id)
    if finding_id is not None:
        stmt = stmt.where(SuggestedFix.finding_id == finding_id)
    if verification_status is not None:
        stmt = stmt.where(SuggestedFix.verification_status == verification_status)

    rows = db.execute(stmt.order_by(SuggestedFix.created_at.desc())).all()
    items = []
    for fix, finding in rows:
        runs = (
            db.execute(
                select(TestRun)
                .where(
                    TestRun.suggested_fix_id == fix.id,
                    TestRun.organization_id == ctx.organization.id,
                )
                .order_by(TestRun.created_at.asc())
            )
            .scalars()
            .all()
        )
        items.append(_serialize_fix(fix, finding, runs))
    return success_response(items)


@router.post("/fixes/generate", status_code=status.HTTP_200_OK)
def generate_missing_fixes(
    body: GenerateMissingFixesRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.REVIEWER)),
    db: Session = Depends(get_db),
):
    """Synthesize missing SuggestedFix proposals for existing findings from stored snapshots."""
    f_stmt = select(Finding).where(Finding.organization_id == ctx.organization.id)
    if body.review_id is not None:
        f_stmt = f_stmt.where(Finding.review_id == body.review_id)
    findings = db.execute(f_stmt.order_by(Finding.created_at.desc(), Finding.code.asc())).scalars().all()

    existing_rows = db.execute(
        select(SuggestedFix.finding_id, SuggestedFix.diff_patch, Finding.review_id, Finding.file_path)
        .join(Finding, SuggestedFix.finding_id == Finding.id)
        .where(SuggestedFix.organization_id == ctx.organization.id)
    ).all()
    existing_finding_ids = {r[0] for r in existing_rows}
    seen_patches_by_review: dict[uuid.UUID, set[tuple[str, str]]] = {}
    for _fid, diff_patch, rid, fpath in existing_rows:
        seen_patches_by_review.setdefault(rid, set()).add((fpath, diff_patch))

    storage_root = get_settings().storage_path
    created: list[dict] = []
    skipped_count = 0

    for finding in findings:
        if finding.id in existing_finding_ids:
            skipped_count += 1
            continue
        project_dir = storage_root / str(ctx.organization.id) / str(finding.review_id)
        if not project_dir.exists():
            skipped_count += 1
            continue
        candidate = generate_fix_for_finding(finding=finding, project_dir=project_dir)
        if candidate is None:
            skipped_count += 1
            continue
        review_patches = seen_patches_by_review.setdefault(finding.review_id, set())
        patch_key = (candidate.target_file, candidate.diff_patch)
        if patch_key in review_patches:
            skipped_count += 1
            continue
        review_patches.add(patch_key)
        fix = SuggestedFix(
            finding_id=finding.id,
            organization_id=ctx.organization.id,
            diff_patch=candidate.diff_patch,
            explanation=candidate.explanation,
            generated_test_code=candidate.generated_test_code,
            verification_status=FixVerificationStatus.PENDING,
        )
        db.add(fix)
        db.flush()
        created.append(_serialize_fix(fix, finding, []))

    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="fix.batch_generated",
        resource_type="suggested_fix",
        resource_id=str(body.review_id) if body.review_id else str(ctx.organization.id),
        request=request,
        details={"created_count": len(created), "skipped_count": skipped_count},
    )
    db.commit()
    return success_response(
        {
            "created_count": len(created),
            "skipped_count": skipped_count,
            "fixes": created,
        }
    )


@router.post("/findings/{finding_id}/fixes", status_code=status.HTTP_201_CREATED)
def generate_finding_fix(
    finding_id: uuid.UUID,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.REVIEWER)),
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

    project_dir = get_settings().storage_path / str(ctx.organization.id) / str(finding.review_id)
    if not project_dir.exists():
        raise NotFoundError("Source snapshot for this review is no longer available.")

    candidate = generate_fix_for_finding(finding=finding, project_dir=project_dir)
    if candidate is None:
        raise BadRequestError(
            "Unable to synthesize a validated patch automatically for this finding."
        )

    fix = SuggestedFix(
        finding_id=finding.id,
        organization_id=ctx.organization.id,
        diff_patch=candidate.diff_patch,
        explanation=candidate.explanation,
        generated_test_code=candidate.generated_test_code,
        verification_status=FixVerificationStatus.PENDING,
    )
    db.add(fix)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="fix.generated",
        resource_type="suggested_fix",
        resource_id=str(fix.id),
        request=request,
        details={"finding_id": str(finding.id), "file": finding.file_path},
    )
    db.commit()
    db.refresh(fix)
    return success_response(_serialize_fix(fix, finding, []))


@router.post("/fixes/{fix_id}/approve")
def approve_fix(
    fix_id: uuid.UUID,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.REVIEWER)),
    db: Session = Depends(get_db),
):
    row = db.execute(
        select(SuggestedFix, Finding)
        .join(Finding, SuggestedFix.finding_id == Finding.id)
        .where(
            SuggestedFix.id == fix_id,
            SuggestedFix.organization_id == ctx.organization.id,
        )
    ).first()
    if row is None:
        raise NotFoundError("Suggested fix not found.")
    fix, finding = row

    fix.approved_by_user_id = ctx.user.id
    fix.approved_at = datetime.now(UTC)
    finding.status = FindingStatus.ACCEPTED

    db.add(
        Feedback(
            finding_id=finding.id,
            user_id=ctx.user.id,
            organization_id=ctx.organization.id,
            action=FeedbackAction.FIX_ACCEPTED,
            comment="Explicitly approved by reviewer; original project snapshot remains unmodified.",
        )
    )
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="fix.approved",
        resource_type="suggested_fix",
        resource_id=str(fix.id),
        request=request,
        details={"finding_id": str(finding.id), "file": finding.file_path},
    )
    db.commit()
    db.refresh(fix)
    return success_response(_serialize_fix(fix, finding))


@router.post("/fixes/{fix_id}/reject")
def reject_fix(
    fix_id: uuid.UUID,
    body: RejectFixRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.REVIEWER)),
    db: Session = Depends(get_db),
):
    row = db.execute(
        select(SuggestedFix, Finding)
        .join(Finding, SuggestedFix.finding_id == Finding.id)
        .where(
            SuggestedFix.id == fix_id,
            SuggestedFix.organization_id == ctx.organization.id,
        )
    ).first()
    if row is None:
        raise NotFoundError("Suggested fix not found.")
    fix, finding = row

    fix.approved_by_user_id = None
    fix.approved_at = None
    fix.verification_status = FixVerificationStatus.SKIPPED

    db.add(
        Feedback(
            finding_id=finding.id,
            user_id=ctx.user.id,
            organization_id=ctx.organization.id,
            action=FeedbackAction.FIX_REJECTED,
            comment=body.reason or "Rejected by reviewer.",
        )
    )
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="fix.rejected",
        resource_type="suggested_fix",
        resource_id=str(fix.id),
        request=request,
        details={"finding_id": str(finding.id), "reason": body.reason},
    )
    db.commit()
    db.refresh(fix)
    return success_response(_serialize_fix(fix, finding))


@router.post("/fixes/{fix_id}/verify")
def verify_fix(
    fix_id: uuid.UUID,
    body: VerifyFixRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.REVIEWER)),
    db: Session = Depends(get_db),
):
    row = db.execute(
        select(SuggestedFix, Finding, Review)
        .join(Finding, SuggestedFix.finding_id == Finding.id)
        .join(Review, Finding.review_id == Review.id)
        .where(
            SuggestedFix.id == fix_id,
            SuggestedFix.organization_id == ctx.organization.id,
        )
    ).first()
    if row is None:
        raise NotFoundError("Suggested fix not found.")
    fix, finding, review = row

    if fix.approved_at is None:
        raise BadRequestError(
            "Fix must be explicitly approved before running verification tests."
        )

    snapshot_dir = get_settings().storage_path / str(ctx.organization.id) / str(review.id)
    if not snapshot_dir.exists():
        raise NotFoundError("Source snapshot for this review is not available.")

    execution_mode, task_id, actually_verified, fix, finding, recorded_runs = (
        dispatch_fix_verification(
            fix=fix,
            finding=finding,
            organization_id=ctx.organization.id,
            actor_user_id=ctx.user.id,
            run_regression_suite=body.run_regression_suite,
            db=db,
            request=request,
        )
    )

    return success_response(
        {
            "actually_verified": actually_verified,
            "queued": execution_mode == "celery",
            "execution_mode": execution_mode,
            "task_id": task_id,
            "fix": _serialize_fix(fix, finding, recorded_runs),
        }
    )


@router.get("/fixes/{fix_id}/verification-status")
def get_fix_verification_status(
    fix_id: uuid.UUID,
    task_id: str | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    """Return current verification lifecycle state (queued, running, completed, failed)."""
    row = db.execute(
        select(SuggestedFix, Finding)
        .join(Finding, SuggestedFix.finding_id == Finding.id)
        .where(
            SuggestedFix.id == fix_id,
            SuggestedFix.organization_id == ctx.organization.id,
        )
    ).first()
    if row is None:
        raise NotFoundError("Suggested fix not found.")
    fix, finding = row

    runs = (
        db.execute(
            select(TestRun)
            .where(
                TestRun.suggested_fix_id == fix.id,
                TestRun.organization_id == ctx.organization.id,
            )
            .order_by(TestRun.created_at.asc())
        )
        .scalars()
        .all()
    )

    celery_state: str | None = None
    if task_id:
        from celery.exceptions import CeleryError
        from redis.exceptions import RedisError

        try:
            async_result = celery_app.AsyncResult(task_id)
            celery_state = str(async_result.state or "").upper() or None
        except (CeleryError, RedisError, OSError, ValueError):
            celery_state = None

    if fix.verification_status == FixVerificationStatus.PASSED:
        state = "completed"
    elif fix.verification_status in {FixVerificationStatus.FAILED, FixVerificationStatus.SKIPPED}:
        state = "failed"
    elif celery_state in {"STARTED", "RETRY"}:
        state = "running"
    elif celery_state in {"FAILURE", "REVOKED"}:
        state = "failed"
    elif celery_state == "SUCCESS":
        state = "completed"
    else:
        state = "queued"

    return success_response(
        {
            "state": state,
            "celery_state": celery_state,
            "actually_verified": fix.verification_status == FixVerificationStatus.PASSED,
            "fix": _serialize_fix(fix, finding, runs),
        }
    )
