"""Review submission (Python upload MVP), polling, filtering, and report export endpoints."""

import shutil
import uuid
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.authentication.dependencies import OrgContext, require_org_role
from backend.core.audit import record_audit_log
from backend.core.config import get_settings
from backend.core.errors import NotFoundError, success_response
from backend.core.rate_limit import enforce_review_rate_limit
from backend.db.models import (
    ChangedFile,
    Evidence,
    Finding,
    OrgRole,
    RepoProvider,
    Repository,
    Review,
    ReviewSourceType,
    ReviewStatus,
    Severity,
    SuggestedFix,
    VerificationStatus,
)
from backend.db.session import get_db
from backend.findings.router import serialize_finding
from backend.repositories.ingestion import ingest_uploaded_files
from backend.reviews.exporter import render_review_markdown
from backend.reviews.tasks import dispatch_review_job

router = APIRouter(prefix="/reviews", tags=["reviews"])


def _resolve_upload_repository(
    db: Session,
    *,
    ctx: OrgContext,
    repository_id: uuid.UUID | None,
    project_name: str | None,
    first_filename: str,
) -> Repository:
    if repository_id is not None:
        repo = db.execute(
            select(Repository).where(
                Repository.id == repository_id,
                Repository.organization_id == ctx.organization.id,
            )
        ).scalar_one_or_none()
        if repo is None:
            raise NotFoundError("Repository not found in active organization.")
        return repo

    inferred_name = (project_name or Path(first_filename).stem or "python-project").strip()
    existing = db.execute(
        select(Repository).where(
            Repository.organization_id == ctx.organization.id,
            Repository.provider == RepoProvider.UPLOAD,
            Repository.full_name == inferred_name,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    repo = Repository(
        organization_id=ctx.organization.id,
        provider=RepoProvider.UPLOAD,
        full_name=inferred_name,
        default_branch="main",
        primary_language="python",
        is_active=True,
    )
    db.add(repo)
    db.flush()
    return repo


def _load_review_payload(
    db: Session,
    *,
    review_id: uuid.UUID,
    organization_id: uuid.UUID,
    include_findings: bool = True,
    severity: Severity | None = None,
    category: str | None = None,
    verification_status: VerificationStatus | None = None,
) -> dict:
    row = db.execute(
        select(Review, Repository.full_name)
        .join(Repository, Review.repository_id == Repository.id)
        .where(
            Review.id == review_id,
            Review.organization_id == organization_id,
        )
    ).first()
    if row is None:
        raise NotFoundError("Review not found.")
    review, repo_name = row

    changed_files = (
        db.execute(
            select(ChangedFile)
            .where(ChangedFile.review_id == review.id, ChangedFile.organization_id == organization_id)
            .order_by(ChangedFile.file_path.asc())
        )
        .scalars()
        .all()
    )

    findings_payload: list[dict] = []
    if include_findings:
        f_filters = [
            Finding.review_id == review.id,
            Finding.organization_id == organization_id,
        ]
        if severity is not None:
            f_filters.append(Finding.severity == severity)
        if category:
            f_filters.append(Finding.category == category)
        if verification_status is not None:
            f_filters.append(Finding.verification_status == verification_status)

        findings = (
            db.execute(select(Finding).where(*f_filters).order_by(Finding.code.asc()))
            .scalars()
            .all()
        )
        for f in findings:
            ev_rows = (
                db.execute(
                    select(Evidence)
                    .where(Evidence.finding_id == f.id, Evidence.organization_id == organization_id)
                    .order_by(Evidence.created_at.asc())
                )
                .scalars()
                .all()
            )
            fix_rows = (
                db.execute(
                    select(SuggestedFix)
                    .where(
                        SuggestedFix.finding_id == f.id,
                        SuggestedFix.organization_id == organization_id,
                    )
                    .order_by(SuggestedFix.created_at.asc())
                )
                .scalars()
                .all()
            )
            findings_payload.append(serialize_finding(f, ev_rows, fix_rows))

    token_meta = review.token_usage or {}
    return {
        "id": str(review.id),
        "repository_id": str(review.repository_id),
        "repository_name": repo_name,
        "source_type": review.source_type.value,
        "status": review.status.value,
        "quality_score": review.quality_score,
        "latency_ms": review.latency_ms,
        "token_usage": token_meta,
        "ai_report": token_meta.get("report_summary"),
        "architecture_impact": token_meta.get("architecture_impact"),
        "test_gaps": token_meta.get("test_gaps", []),
        "agents_executed": token_meta.get("agents_executed", []),
        "started_at": review.started_at.isoformat(),
        "completed_at": review.completed_at.isoformat() if review.completed_at else None,
        "changed_files": [
            {
                "id": str(cf.id),
                "file_path": cf.file_path,
                "language": cf.language,
                "additions": cf.additions,
                "patch_hash": cf.patch_hash,
            }
            for cf in changed_files
        ],
        "findings": findings_payload,
    }


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def submit_python_review(
    request: Request,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    repository_id: uuid.UUID | None = Form(default=None),
    project_name: str | None = Form(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    enforce_review_rate_limit(
        request,
        user_id=str(ctx.user.id),
        organization_id=str(ctx.organization.id),
    )
    settings = get_settings()
    review_uuid = uuid.uuid4()
    project_dir = settings.storage_path / str(ctx.organization.id) / str(review_uuid)

    try:
        stored_files = await ingest_uploaded_files(
            files,
            project_dir,
            max_upload_bytes=settings.max_upload_mb * 1024 * 1024,
        )
    except Exception:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise

    first_name = files[0].filename if files and files[0].filename else "python-project"
    repo = _resolve_upload_repository(
        db,
        ctx=ctx,
        repository_id=repository_id,
        project_name=project_name,
        first_filename=first_name,
    )

    review = Review(
        id=review_uuid,
        organization_id=ctx.organization.id,
        repository_id=repo.id,
        triggered_by_user_id=ctx.user.id,
        source_type=ReviewSourceType.UPLOAD,
        status=ReviewStatus.QUEUED,
    )
    db.add(review)
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="review.submitted",
        resource_type="review",
        resource_id=str(review.id),
        request=request,
        details={
            "repository_id": str(repo.id),
            "repository_name": repo.full_name,
            "uploaded_files_count": len(stored_files),
        },
    )
    db.commit()

    session_factory = sessionmaker(
        bind=db.get_bind(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    execution_mode = dispatch_review_job(
        review.id,
        project_dir,
        background_tasks,
        session_factory,
        organization_id=ctx.organization.id,
    )

    return success_response(
        {
            "review_id": str(review.id),
            "repository_id": str(repo.id),
            "repository_name": repo.full_name,
            "status": review.status.value,
            "execution_mode": execution_mode,
            "poll_url": f"{settings.api_v1_prefix}/reviews/{review.id}",
        }
    )


@router.get("")
def list_reviews(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    repository_id: uuid.UUID | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    filters = [Review.organization_id == ctx.organization.id]
    if repository_id is not None:
        filters.append(Review.repository_id == repository_id)

    total = db.execute(select(func.count(Review.id)).where(*filters)).scalar_one()
    reviews = (
        db.execute(
            select(Review, Repository.full_name)
            .join(Repository, Review.repository_id == Repository.id)
            .where(*filters)
            .order_by(Review.started_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        .all()
    )

    items = []
    for review, repo_name in reviews:
        finding_count = db.execute(
            select(func.count(Finding.id)).where(
                Finding.review_id == review.id,
                Finding.organization_id == ctx.organization.id,
            )
        ).scalar_one()
        items.append(
            {
                "id": str(review.id),
                "repository_id": str(review.repository_id),
                "repository_name": repo_name,
                "source_type": review.source_type.value,
                "status": review.status.value,
                "quality_score": review.quality_score,
                "latency_ms": review.latency_ms,
                "findings_count": finding_count,
                "started_at": review.started_at.isoformat(),
                "completed_at": review.completed_at.isoformat() if review.completed_at else None,
            }
        )

    return success_response(
        items,
        pagination={"page": page, "limit": limit, "total": total},
    )


@router.get("/{review_id}")
def get_review(
    review_id: uuid.UUID,
    include_findings: bool = Query(default=True),
    severity: Severity | None = Query(default=None),
    category: str | None = Query(default=None),
    verification_status: VerificationStatus | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    payload = _load_review_payload(
        db,
        review_id=review_id,
        organization_id=ctx.organization.id,
        include_findings=include_findings,
        severity=severity,
        category=category,
        verification_status=verification_status,
    )
    return success_response(payload)


@router.get("/{review_id}/export")
def export_review_report(
    review_id: uuid.UUID,
    export_format: str = Query(default="markdown", alias="format", pattern="^(markdown|json)$"),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    payload = _load_review_payload(
        db,
        review_id=review_id,
        organization_id=ctx.organization.id,
        include_findings=True,
    )
    if export_format == "json":
        return success_response(payload)

    markdown = render_review_markdown(payload)
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="sentinel-review-{review_id}.md"'
        },
    )
