"""Endpoints for custom review rules, finding feedback, and repository learnings."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import OrgContext, require_org_role
from backend.core.audit import record_audit_log
from backend.core.errors import NotFoundError, success_response
from backend.db.models import (
    Feedback,
    FeedbackAction,
    Finding,
    FindingStatus,
    Learning,
    LearningScope,
    OrgRole,
    ReviewRule,
    RuleType,
    Severity,
)
from backend.db.session import get_db

router = APIRouter(tags=["rules_and_learnings"])


class CreateRuleRequest(BaseModel):
    repository_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=2, max_length=2000)
    rule_type: RuleType
    rule_payload: dict[str, Any] = Field(default_factory=dict)
    severity_override: Severity | None = None


class ToggleRuleRequest(BaseModel):
    is_enabled: bool


class FindingFeedbackRequest(BaseModel):
    action: FeedbackAction
    comment: str | None = Field(default=None, max_length=2000)
    create_learning: bool = False


class ToggleLearningRequest(BaseModel):
    is_active: bool


@router.get("/rules")
def list_rules(
    repository_id: uuid.UUID | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    stmt = select(ReviewRule).where(ReviewRule.organization_id == ctx.organization.id)
    if repository_id is not None:
        stmt = stmt.where(ReviewRule.repository_id == repository_id)
    rules = db.execute(stmt.order_by(ReviewRule.created_at.desc())).scalars().all()
    return success_response(
        [
            {
                "id": str(r.id),
                "repository_id": str(r.repository_id) if r.repository_id else None,
                "name": r.name,
                "description": r.description,
                "rule_type": r.rule_type.value,
                "rule_payload": r.rule_payload,
                "severity_override": r.severity_override.value if r.severity_override else None,
                "is_enabled": r.is_enabled,
                "created_at": r.created_at.isoformat(),
            }
            for r in rules
        ]
    )


@router.post("/rules", status_code=status.HTTP_201_CREATED)
def create_rule(
    body: CreateRuleRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
):
    rule = ReviewRule(
        organization_id=ctx.organization.id,
        repository_id=body.repository_id,
        name=body.name.strip(),
        description=body.description.strip(),
        rule_type=body.rule_type,
        rule_payload=body.rule_payload,
        severity_override=body.severity_override,
        is_enabled=True,
    )
    db.add(rule)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="rule.created",
        resource_type="review_rule",
        resource_id=str(rule.id),
        request=request,
        details={"name": rule.name, "rule_type": rule.rule_type.value},
    )
    db.commit()
    db.refresh(rule)
    return success_response(
        {
            "id": str(rule.id),
            "name": rule.name,
            "description": rule.description,
            "rule_type": rule.rule_type.value,
            "rule_payload": rule.rule_payload,
            "severity_override": rule.severity_override.value if rule.severity_override else None,
            "is_enabled": rule.is_enabled,
            "created_at": rule.created_at.isoformat(),
        }
    )


@router.patch("/rules/{rule_id}")
def toggle_rule(
    rule_id: uuid.UUID,
    body: ToggleRuleRequest,
    ctx: OrgContext = Depends(require_org_role(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
):
    rule = db.execute(
        select(ReviewRule).where(
            ReviewRule.id == rule_id,
            ReviewRule.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if rule is None:
        raise NotFoundError("Rule not found.")
    rule.is_enabled = body.is_enabled
    db.commit()
    return success_response({"id": str(rule.id), "is_enabled": rule.is_enabled})


@router.post("/findings/{finding_id}/feedback", status_code=status.HTTP_201_CREATED)
def submit_finding_feedback(
    finding_id: uuid.UUID,
    body: FindingFeedbackRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.MEMBER)),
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

    fb = Feedback(
        finding_id=finding.id,
        user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        action=body.action,
        comment=body.comment,
    )
    db.add(fb)
    db.flush()

    if body.action in {FeedbackAction.FALSE_POSITIVE, FeedbackAction.WONT_FIX}:
        finding.status = FindingStatus.DISMISSED
    elif body.action == FeedbackAction.HELPFUL:
        finding.status = FindingStatus.ACCEPTED

    created_learning: Learning | None = None
    if body.create_learning:
        guidance = (
            body.comment.strip()
            if body.comment and body.comment.strip()
            else f"Reviewer marked '{finding.title}' ({finding.category}) as {body.action.value}."
        )
        created_learning = Learning(
            organization_id=ctx.organization.id,
            repository_id=finding.repository_id,
            source_feedback_id=fb.id,
            pattern_summary=f"{finding.engine_name}: {finding.title} in {finding.file_path}",
            rule_guidance=guidance,
            scope=LearningScope.REPO,
            is_active=True,
        )
        db.add(created_learning)
        db.flush()

    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="finding.feedback_submitted",
        resource_type="finding",
        resource_id=str(finding.id),
        request=request,
        details={
            "feedback_action": body.action.value,
            "create_learning": body.create_learning,
            "vector_indexing_enabled": ctx.organization.vector_indexing_enabled,
        },
    )
    db.commit()

    return success_response(
        {
            "feedback_id": str(fb.id),
            "finding_status": finding.status.value,
            "learning": (
                {
                    "id": str(created_learning.id),
                    "pattern_summary": created_learning.pattern_summary,
                    "rule_guidance": created_learning.rule_guidance,
                    "is_active": created_learning.is_active,
                }
                if created_learning is not None
                else None
            ),
        }
    )


@router.get("/learnings")
def list_learnings(
    repository_id: uuid.UUID | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    stmt = select(Learning).where(Learning.organization_id == ctx.organization.id)
    if repository_id is not None:
        stmt = stmt.where(Learning.repository_id == repository_id)
    items = db.execute(stmt.order_by(Learning.created_at.desc())).scalars().all()
    return success_response(
        [
            {
                "id": str(lr.id),
                "repository_id": str(lr.repository_id) if lr.repository_id else None,
                "pattern_summary": lr.pattern_summary,
                "rule_guidance": lr.rule_guidance,
                "scope": lr.scope.value,
                "is_active": lr.is_active,
                "created_at": lr.created_at.isoformat(),
            }
            for lr in items
        ]
    )


@router.patch("/learnings/{learning_id}")
def toggle_learning(
    learning_id: uuid.UUID,
    body: ToggleLearningRequest,
    ctx: OrgContext = Depends(require_org_role(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
):
    lr = db.execute(
        select(Learning).where(
            Learning.id == learning_id,
            Learning.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if lr is None:
        raise NotFoundError("Learning not found.")
    lr.is_active = body.is_active
    db.commit()
    return success_response({"id": str(lr.id), "is_active": lr.is_active})
