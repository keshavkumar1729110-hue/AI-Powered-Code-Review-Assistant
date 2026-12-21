"""Repository registration and listing endpoints."""

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import OrgContext, require_org_role
from backend.core.audit import record_audit_log
from backend.core.errors import ConflictError, success_response
from backend.db.models import (
    Finding,
    FindingStatus,
    OrgRole,
    RepoProvider,
    Repository,
    Review,
    Severity,
)
from backend.db.session import get_db

router = APIRouter(prefix="/repositories", tags=["repositories"])


class ConnectRepositoryRequest(BaseModel):
    provider: RepoProvider = RepoProvider.UPLOAD
    full_name: str = Field(min_length=2, max_length=300)
    default_branch: str = Field(default="main", min_length=1, max_length=120)
    primary_language: str = Field(default="python", min_length=1, max_length=64)
    external_id: str | None = Field(default=None, max_length=255)
    installation_id: str | None = Field(default=None, max_length=128)


@router.get("")
def list_repositories(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    base_filter = [Repository.organization_id == ctx.organization.id]
    if search:
        base_filter.append(Repository.full_name.ilike(f"%{search.strip()}%"))

    total = db.execute(select(func.count(Repository.id)).where(*base_filter)).scalar_one()

    repos = (
        db.execute(
            select(Repository)
            .where(*base_filter)
            .order_by(Repository.created_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        .scalars()
        .all()
    )

    items = []
    for repo in repos:
        latest_review = (
            db.execute(
                select(Review)
                .where(
                    Review.repository_id == repo.id,
                    Review.organization_id == ctx.organization.id,
                )
                .order_by(Review.started_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        open_critical_count = db.execute(
            select(func.count(Finding.id)).where(
                Finding.repository_id == repo.id,
                Finding.organization_id == ctx.organization.id,
                Finding.status == FindingStatus.OPEN,
                Finding.severity.in_([Severity.CRITICAL, Severity.HIGH]),
            )
        ).scalar_one()
        items.append(
            {
                "id": str(repo.id),
                "organization_id": str(repo.organization_id),
                "provider": repo.provider.value,
                "full_name": repo.full_name,
                "default_branch": repo.default_branch,
                "primary_language": repo.primary_language,
                "is_active": repo.is_active,
                "last_review_score": latest_review.quality_score if latest_review else None,
                "last_review_status": latest_review.status.value if latest_review else None,
                "open_high_risk_count": open_critical_count,
                "created_at": repo.created_at.isoformat(),
            }
        )

    return success_response(
        items,
        pagination={"page": page, "limit": limit, "total": total},
    )


@router.post("/connect", status_code=status.HTTP_201_CREATED)
def connect_repository(
    body: ConnectRepositoryRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
):
    normalized_name = body.full_name.strip()
    existing = db.execute(
        select(Repository).where(
            Repository.organization_id == ctx.organization.id,
            Repository.provider == body.provider,
            Repository.full_name == normalized_name,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            f"Repository '{normalized_name}' ({body.provider.value}) is already connected."
        )

    repo = Repository(
        organization_id=ctx.organization.id,
        provider=body.provider,
        external_id=body.external_id,
        full_name=normalized_name,
        default_branch=body.default_branch.strip(),
        primary_language=body.primary_language.strip().lower(),
        installation_id=body.installation_id,
        is_active=True,
    )
    db.add(repo)
    db.flush()

    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="repository.connected",
        resource_type="repository",
        resource_id=str(repo.id),
        request=request,
        details={"provider": repo.provider.value, "full_name": repo.full_name},
    )
    db.commit()
    db.refresh(repo)

    return success_response(
        {
            "id": str(repo.id),
            "organization_id": str(repo.organization_id),
            "provider": repo.provider.value,
            "full_name": repo.full_name,
            "default_branch": repo.default_branch,
            "primary_language": repo.primary_language,
            "is_active": repo.is_active,
            "webhook_status": "not_configured" if repo.provider != RepoProvider.UPLOAD else "local_upload",
            "created_at": repo.created_at.isoformat(),
        }
    )
