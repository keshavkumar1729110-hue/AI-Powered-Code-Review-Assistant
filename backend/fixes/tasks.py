"""Celery task and dispatcher for sandboxed fix verification."""

import uuid

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.audit import record_audit_log
from backend.core.config import get_settings
from backend.core.errors import BadRequestError, NotFoundError
from backend.core.logging import get_logger
from backend.db.models import (
    Finding,
    FindingStatus,
    FixVerificationStatus,
    Review,
    SuggestedFix,
    TestRun,
    VerificationStatus,
)
from backend.db.session import set_rls_org_context
from backend.reviews.celery_app import celery_app
from backend.reviews.tasks import _redis_broker_reachable
from engines.verification.sandbox_runner import verify_patch_in_sandbox

logger = get_logger(__name__)


def execute_fix_verification(
    *,
    fix_id: uuid.UUID,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    run_regression_suite: bool,
    db: Session,
    request: Request | None = None,
) -> tuple[bool, SuggestedFix, Finding, list[TestRun]]:
    """Run before/after sandbox verification for an approved SuggestedFix and persist results."""
    set_rls_org_context(db, organization_id)

    row = db.execute(
        select(SuggestedFix, Finding, Review)
        .join(Finding, SuggestedFix.finding_id == Finding.id)
        .join(Review, Finding.review_id == Review.id)
        .where(
            SuggestedFix.id == fix_id,
            SuggestedFix.organization_id == organization_id,
        )
    ).first()
    if row is None:
        raise NotFoundError("Suggested fix not found.")
    fix, finding, review = row

    if fix.approved_at is None:
        raise BadRequestError(
            "Fix must be explicitly approved before running verification tests."
        )

    snapshot_dir = get_settings().storage_path / str(organization_id) / str(review.id)
    if not snapshot_dir.exists():
        raise NotFoundError("Source snapshot for this review is not available.")

    repro_res, patch_res = verify_patch_in_sandbox(
        source_snapshot=snapshot_dir,
        diff_patch=fix.diff_patch,
        generated_test_code=fix.generated_test_code,
        run_regression_suite=run_regression_suite,
    )

    recorded_runs: list[TestRun] = []
    if repro_res is not None:
        repro_row = TestRun(
            suggested_fix_id=fix.id,
            review_id=review.id,
            organization_id=organization_id,
            run_type=repro_res.run_type,
            runner_image=repro_res.runner_image,
            exit_code=repro_res.exit_code,
            passed_count=repro_res.passed_count,
            failed_count=repro_res.failed_count,
            duration_ms=repro_res.duration_ms,
            stdout_excerpt=repro_res.stdout_excerpt,
            stderr_excerpt=repro_res.stderr_excerpt,
        )
        db.add(repro_row)
        recorded_runs.append(repro_row)
        if repro_res.exit_code != 0 and finding.verification_status in {
            VerificationStatus.DETECTED,
            VerificationStatus.EVIDENCE_SUPPORTED,
        }:
            finding.verification_status = VerificationStatus.REPRODUCED

    patch_row = TestRun(
        suggested_fix_id=fix.id,
        review_id=review.id,
        organization_id=organization_id,
        run_type=patch_res.run_type,
        runner_image=patch_res.runner_image,
        exit_code=patch_res.exit_code,
        passed_count=patch_res.passed_count,
        failed_count=patch_res.failed_count,
        duration_ms=patch_res.duration_ms,
        stdout_excerpt=patch_res.stdout_excerpt,
        stderr_excerpt=patch_res.stderr_excerpt,
    )
    db.add(patch_row)
    recorded_runs.append(patch_row)

    actually_verified = (
        patch_res.container_isolated
        and patch_res.exit_code == 0
        and patch_res.passed_count >= 1
        and patch_res.failed_count == 0
    )
    if actually_verified:
        fix.verification_status = FixVerificationStatus.PASSED
        finding.verification_status = VerificationStatus.FIX_VERIFIED
        finding.status = FindingStatus.FIXED
    elif patch_res.exit_code == 5 and patch_res.passed_count == 0:
        fix.verification_status = FixVerificationStatus.SKIPPED
    else:
        fix.verification_status = FixVerificationStatus.FAILED

    record_audit_log(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="fix.verified",
        resource_type="suggested_fix",
        resource_id=str(fix.id),
        request=request,
        details={
            "finding_id": str(finding.id),
            "actually_verified": actually_verified,
            "verification_status": fix.verification_status.value,
            "exit_code": patch_res.exit_code,
            "passed_count": patch_res.passed_count,
            "failed_count": patch_res.failed_count,
            "runner_image": patch_res.runner_image,
        },
    )
    db.commit()
    db.refresh(fix)
    db.refresh(finding)
    return actually_verified, fix, finding, recorded_runs


@celery_app.task(name="sentinel.verify_fix")
def verify_fix_task(
    fix_id_str: str,
    organization_id_str: str,
    actor_user_id_str: str | None = None,
    run_regression_suite: bool = True,
) -> dict:
    """Celery task executing sandboxed fix verification with tenant RLS context."""
    from backend.db.session import SessionLocal

    fix_id = uuid.UUID(fix_id_str)
    org_id = uuid.UUID(organization_id_str)
    actor_id = uuid.UUID(actor_user_id_str) if actor_user_id_str else None

    db = SessionLocal()
    try:
        set_rls_org_context(db, org_id)
        actually_verified, fix, _finding, _runs = execute_fix_verification(
            fix_id=fix_id,
            organization_id=org_id,
            actor_user_id=actor_id,
            run_regression_suite=run_regression_suite,
            db=db,
        )
        return {
            "fix_id": fix_id_str,
            "actually_verified": actually_verified,
            "verification_status": fix.verification_status.value,
        }
    finally:
        db.close()


def dispatch_fix_verification(
    *,
    fix: SuggestedFix,
    finding: Finding,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    run_regression_suite: bool,
    db: Session,
    request: Request | None = None,
) -> tuple[str, str | None, bool, SuggestedFix, Finding, list[TestRun]]:
    """Dispatch fix verification to Celery when Redis broker is reachable, else run locally."""
    if _redis_broker_reachable():
        fix.verification_status = FixVerificationStatus.PENDING
        db.commit()
        db.refresh(fix)
        async_res = verify_fix_task.delay(
            str(fix.id),
            str(organization_id),
            str(actor_user_id),
            run_regression_suite,
        )
        logger.info(
            "Dispatched fix verification to Celery worker",
            extra={"extra_data": {"fix_id": str(fix.id), "task_id": str(async_res.id)}},
        )
        return "celery", str(async_res.id), False, fix, finding, []

    actually_verified, updated_fix, updated_finding, runs = execute_fix_verification(
        fix_id=fix.id,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        run_regression_suite=run_regression_suite,
        db=db,
        request=request,
    )
    return "local", None, actually_verified, updated_fix, updated_finding, runs
