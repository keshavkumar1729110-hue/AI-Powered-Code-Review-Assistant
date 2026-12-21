"""Organization management, RBAC membership administration, and audit logs."""

import re
import secrets

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import OrgContext, get_current_user, require_org_role
from backend.core.audit import record_audit_log
from backend.core.errors import AuthorizationError, ConflictError, NotFoundError, success_response
from backend.db.models import AuditLog, Membership, Organization, OrgRole, User
from backend.db.session import get_db, set_rls_org_context

router = APIRouter(prefix="/organizations", tags=["organizations"])


class CreateOrgRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    plan_tier: str = Field(default="free", pattern="^(free|pro|enterprise)$")


class AddMemberRequest(BaseModel):
    email: EmailStr
    role: OrgRole = OrgRole.MEMBER


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "org"
    return f"{base[:90]}-{secrets.token_hex(3)}"


@router.get("")
def list_organizations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Membership, Organization)
        .join(Organization, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Organization.created_at.asc())
    )
    rows = db.execute(stmt).all()
    items = [
        {
            "id": str(org.id),
            "name": org.name,
            "slug": org.slug,
            "plan_tier": org.plan_tier,
            "retention_days": org.retention_days,
            "vector_indexing_enabled": org.vector_indexing_enabled,
            "role": membership.role.value,
            "created_at": org.created_at.isoformat(),
        }
        for membership, org in rows
    ]
    return success_response(items)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_organization(
    body: CreateOrgRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org = Organization(
        name=body.name.strip(),
        slug=_slugify(body.name),
        plan_tier=body.plan_tier,
    )
    db.add(org)
    db.flush()

    set_rls_org_context(db, org.id)

    membership = Membership(
        user_id=user.id,
        organization_id=org.id,
        role=OrgRole.OWNER,
    )
    db.add(membership)
    record_audit_log(
        db,
        organization_id=org.id,
        actor_user_id=user.id,
        action="organization.created",
        resource_type="organization",
        resource_id=str(org.id),
        request=request,
        details={"name": org.name, "slug": org.slug},
    )
    db.commit()
    db.refresh(org)

    return success_response(
        {
            "id": str(org.id),
            "name": org.name,
            "slug": org.slug,
            "plan_tier": org.plan_tier,
            "role": OrgRole.OWNER.value,
            "created_at": org.created_at.isoformat(),
        }
    )


@router.get("/current/members")
def list_members(
    ctx: OrgContext = Depends(require_org_role(OrgRole.VIEWER)),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Membership, User)
        .join(User, Membership.user_id == User.id)
        .where(Membership.organization_id == ctx.organization.id)
        .order_by(Membership.created_at.asc())
    )
    rows = db.execute(stmt).all()
    items = [
        {
            "membership_id": str(membership.id),
            "user_id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "role": membership.role.value,
            "created_at": membership.created_at.isoformat(),
        }
        for membership, user in rows
    ]
    return success_response(items)


@router.post("/current/members", status_code=status.HTTP_201_CREATED)
def add_member(
    body: AddMemberRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
):
    if body.role == OrgRole.OWNER and ctx.role != OrgRole.OWNER:
        raise AuthorizationError("Only an organization owner can assign the owner role.")

    target_email = body.email.strip().lower()
    target_user = db.execute(select(User).where(User.email == target_email)).scalar_one_or_none()
    if target_user is None:
        raise NotFoundError(f"No user registered with email '{target_email}'.")

    existing = db.execute(
        select(Membership).where(
            Membership.user_id == target_user.id,
            Membership.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("User is already a member of this organization.")

    membership = Membership(
        user_id=target_user.id,
        organization_id=ctx.organization.id,
        role=body.role,
    )
    db.add(membership)
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="organization.member_added",
        resource_type="membership",
        resource_id=str(target_user.id),
        request=request,
        details={"email": target_email, "role": body.role.value},
    )
    db.commit()
    db.refresh(membership)

    return success_response(
        {
            "membership_id": str(membership.id),
            "user_id": str(target_user.id),
            "email": target_user.email,
            "full_name": target_user.full_name,
            "role": membership.role.value,
            "created_at": membership.created_at.isoformat(),
        }
    )


@router.get("/current/audit-logs")
def list_audit_logs(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=25, ge=1, le=100),
    ctx: OrgContext = Depends(require_org_role(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
):
    total = db.execute(
        select(func.count(AuditLog.id)).where(AuditLog.organization_id == ctx.organization.id)
    ).scalar_one()

    stmt = (
        select(AuditLog)
        .where(AuditLog.organization_id == ctx.organization.id)
        .order_by(AuditLog.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    logs = db.execute(stmt).scalars().all()
    items = [
        {
            "id": str(entry.id),
            "actor_user_id": str(entry.actor_user_id) if entry.actor_user_id else None,
            "action": entry.action,
            "resource_type": entry.resource_type,
            "resource_id": entry.resource_id,
            "ip_address": entry.ip_address,
            "details": entry.details_json,
            "created_at": entry.created_at.isoformat(),
        }
        for entry in logs
    ]
    return success_response(
        items,
        pagination={"page": page, "limit": limit, "total": total},
    )
