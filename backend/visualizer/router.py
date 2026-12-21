"""Visualizer graph API and safe redacted file-content endpoint."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.retrieval.context_slicer import read_redacted_source_file
from backend.authentication.dependencies import OrgContext, require_org_role
from backend.core.config import get_settings
from backend.core.errors import NotFoundError, success_response
from backend.db.models import Finding, OrgRole, Repository, Review
from backend.db.session import get_db
from engines.code_visualization.graph_builder import build_execution_visualization

router = APIRouter(prefix="/reviews", tags=["visualizer"])


@router.get("/{review_id}/visualizer")
def get_review_visualizer(
    review_id: uuid.UUID,
    file_path: str | None = Query(default=None),
    function_name: str | None = Query(default=None),
    finding_id: str | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    row = db.execute(
        select(Review, Repository.full_name)
        .join(Repository, Review.repository_id == Repository.id)
        .where(Review.id == review_id, Review.organization_id == ctx.organization.id)
    ).first()
    if row is None:
        raise NotFoundError("Review not found.")
    review, repo_name = row

    project_dir = get_settings().storage_path / str(ctx.organization.id) / str(review.id)
    if not project_dir.exists():
        raise NotFoundError("Source snapshot for this review is no longer available.")

    findings = (
        db.execute(
            select(Finding).where(
                Finding.review_id == review.id,
                Finding.organization_id == ctx.organization.id,
            )
        )
        .scalars()
        .all()
    )

    graph_payload = build_execution_visualization(
        project_dir=project_dir,
        findings=findings,
        file_path=file_path,
        function_name=function_name,
        finding_id=finding_id,
    )
    return success_response(
        {
            "review_id": str(review.id),
            "repository_name": repo_name,
            **graph_payload,
        }
    )


@router.get("/{review_id}/files")
def get_review_source_file(
    review_id: uuid.UUID,
    path: str = Query(..., min_length=1),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    review = db.execute(
        select(Review).where(Review.id == review_id, Review.organization_id == ctx.organization.id)
    ).scalar_one_or_none()
    if review is None:
        raise NotFoundError("Review not found.")

    project_dir = get_settings().storage_path / str(ctx.organization.id) / str(review.id)
    if not project_dir.exists():
        raise NotFoundError("Source snapshot for this review is no longer available.")

    content, line_count = read_redacted_source_file(project_dir, path)
    return success_response(
        {
            "review_id": str(review.id),
            "file_path": path.replace("\\", "/").strip("/"),
            "line_count": line_count,
            "content": content,
        }
    )
