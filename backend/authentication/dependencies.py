"""FastAPI dependencies for authentication and 5-tier organization RBAC."""

import uuid
from dataclasses import dataclass

from fastapi import Depends, Header, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.security import decode_token
from backend.core.errors import AuthenticationError, AuthorizationError
from backend.db.models import Membership, Organization, OrgRole, User
from backend.db.session import get_db, set_rls_org_context, set_rls_user_context

bearer_scheme = HTTPBearer(auto_error=False)

ROLE_RANK: dict[OrgRole, int] = {
    OrgRole.VIEWER: 1,
    OrgRole.MEMBER: 2,
    OrgRole.REVIEWER: 3,
    OrgRole.ADMIN: 4,
    OrgRole.OWNER: 5,
}


@dataclass(frozen=True)
class OrgContext:
    user: User
    organization: Organization
    membership: Membership
    role: OrgRole


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate Bearer JWT and return the active User."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials.strip():
        raise AuthenticationError("Authentication credentials were not provided.")

    payload = decode_token(credentials.credentials.strip(), expected_type="access")
    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise AuthenticationError("Malformed subject identifier in token.") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("User account is inactive or not found.")
    set_rls_user_context(db, user.id)
    return user


def resolve_org_context(
    user: User = Depends(get_current_user),
    x_organization_id: str | None = Header(default=None, alias="X-Organization-ID"),
    org_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> OrgContext:
    """Resolve and verify the user's membership in the target organization."""
    raw_org_id = (x_organization_id or org_id or "").strip()

    if raw_org_id:
        try:
            target_org_id = uuid.UUID(raw_org_id)
        except ValueError as exc:
            raise AuthorizationError("Invalid organization identifier format.") from exc

        stmt = (
            select(Membership, Organization)
            .join(Organization, Membership.organization_id == Organization.id)
            .where(Membership.user_id == user.id, Membership.organization_id == target_org_id)
        )
        row = db.execute(stmt).first()
        if row is None:
            raise AuthorizationError("You do not have access to the requested organization.")
        membership, organization = row
    else:
        stmt = (
            select(Membership, Organization)
            .join(Organization, Membership.organization_id == Organization.id)
            .where(Membership.user_id == user.id)
            .order_by(Membership.created_at.asc())
        )
        row = db.execute(stmt).first()
        if row is None:
            raise AuthorizationError("User does not belong to any organization.")
        membership, organization = row

    set_rls_org_context(db, organization.id)
    return OrgContext(
        user=user,
        organization=organization,
        membership=membership,
        role=membership.role,
    )


def require_org_role(min_role: OrgRole):
    """Dependency factory enforcing minimum organization role."""

    def _checker(ctx: OrgContext = Depends(resolve_org_context)) -> OrgContext:
        if ROLE_RANK[ctx.role] < ROLE_RANK[min_role]:
            raise AuthorizationError(
                f"Action requires '{min_role.value}' role or higher (current: '{ctx.role.value}')."
            )
        return ctx

    return _checker
