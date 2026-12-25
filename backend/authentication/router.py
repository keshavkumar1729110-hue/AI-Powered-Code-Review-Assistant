"""Authentication endpoints: register, login, refresh, logout, and current-user profile."""

import re
import secrets
import uuid

from fastapi import APIRouter, Body, Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.authentication.dependencies import (
    OrgContext,
    bearer_scheme,
    get_current_user,
    resolve_org_context,
)
from backend.authentication.revocation import consume_token_payload_once, revoke_token_payload
from backend.authentication.schemas import (
    AuthTokenPayload,
    LoginRequest,
    LogoutRequest,
    OrganizationMembershipSummary,
    RefreshRequest,
    RegisterRequest,
    UserSummary,
)
from backend.authentication.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_dummy_password,
    verify_password,
)
from backend.core.audit import record_audit_log
from backend.core.config import get_settings
from backend.core.errors import (
    AuthenticationError,
    BadRequestError,
    ConflictError,
    ServiceUnavailableError,
    success_response,
)
from backend.core.logging import get_logger
from backend.core.rate_limit import rate_limit_auth
from backend.db.models import Membership, Organization, OrgRole, User
from backend.db.session import get_db, set_rls_org_context, set_rls_user_context

router = APIRouter(prefix="/auth", tags=["authentication"])
logger = get_logger(__name__)


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    return f"{base[:90]}-{secrets.token_hex(3)}"


def _build_auth_payload(user: User, db: Session) -> dict:
    stmt = (
        select(Membership, Organization)
        .join(Organization, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at.asc())
    )
    rows = db.execute(stmt).all()
    orgs = [
        OrganizationMembershipSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            plan_tier=org.plan_tier,
            role=membership.role,
        ).model_dump(mode="json")
        for membership, org in rows
    ]
    payload = AuthTokenPayload(
        access_token=create_access_token(user.id, user.email),
        refresh_token=create_refresh_token(user.id),
        user=UserSummary(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            avatar_url=user.avatar_url,
            is_active=user.is_active,
            created_at=user.created_at,
        ),
        organizations=[OrganizationMembershipSummary(**o) for o in orgs],
    )
    return payload.model_dump(mode="json")


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    request: Request,
    _: None = Depends(rate_limit_auth("register")),
    db: Session = Depends(get_db),
):
    normalized_email = body.email.strip().lower()
    existing = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("An account with this email already exists.")

    user = User(
        email=normalized_email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        is_active=True,
    )
    org_name = body.organization_name.strip() if body.organization_name else f"{body.full_name.strip()}'s Workspace"
    org = Organization(
        name=org_name,
        slug=_slugify(org_name),
        plan_tier="free",
    )
    db.add(user)
    db.add(org)
    db.flush()

    set_rls_user_context(db, user.id)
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
        action="user.registered",
        resource_type="user",
        resource_id=str(user.id),
        request=request,
        details={"email": user.email, "organization_slug": org.slug},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("An account with this email already exists.") from exc
    db.refresh(user)
    return success_response(_build_auth_payload(user, db))


@router.post("/login")
def login(
    body: LoginRequest,
    request: Request,
    _: None = Depends(rate_limit_auth("login")),
    db: Session = Depends(get_db),
):
    if body.provider:
        settings = get_settings()
        if body.provider.lower() == "github" and not (
            settings.github_client_id and settings.github_client_secret
        ):
            raise ServiceUnavailableError(
                "GitHub OAuth is not configured on this server. Use email/password login or configure GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET."
            )
        raise BadRequestError(f"Unsupported OAuth provider '{body.provider}'.")

    if not body.email or not body.password:
        raise BadRequestError("Email and password are required.")

    normalized_email = body.email.strip().lower()
    user = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if user is None:
        verify_dummy_password(body.password)
        logger.warning(
            "Authentication failed",
            extra={"extra_data": {"reason": "invalid_credentials"}},
        )
        raise AuthenticationError("Invalid email or password.")
    if not verify_password(body.password, user.password_hash):
        logger.warning(
            "Authentication failed",
            extra={"extra_data": {"reason": "invalid_credentials"}},
        )
        raise AuthenticationError("Invalid email or password.")
    if not user.is_active:
        logger.warning(
            "Authentication failed",
            extra={"extra_data": {"reason": "account_disabled"}},
        )
        raise AuthenticationError("User account is disabled.")

    set_rls_user_context(db, user.id)
    primary_membership = db.execute(
        select(Membership).where(Membership.user_id == user.id).order_by(Membership.created_at.asc())
    ).scalars().first()
    if primary_membership is not None:
        set_rls_org_context(db, primary_membership.organization_id)
        record_audit_log(
            db,
            organization_id=primary_membership.organization_id,
            actor_user_id=user.id,
            action="user.login",
            resource_type="user",
            resource_id=str(user.id),
            request=request,
        )
        db.commit()

    return success_response(_build_auth_payload(user, db))


@router.post("/refresh")
def refresh_tokens(
    body: RefreshRequest,
    request: Request,
    _: None = Depends(rate_limit_auth("refresh")),
    db: Session = Depends(get_db),
):
    payload = decode_token(body.refresh_token, expected_type="refresh")
    try:
        user_id = uuid.UUID(payload["sub"])
    except (ValueError, KeyError, TypeError) as exc:
        raise AuthenticationError("Malformed subject identifier in refresh token.") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        logger.warning(
            "Refresh failed",
            extra={"extra_data": {"reason": "account_inactive_or_missing"}},
        )
        raise AuthenticationError("User account is inactive or not found.")

    set_rls_user_context(db, user.id)
    # Single-use refresh token rotation: atomically consume to prevent replay races
    if not consume_token_payload_once(payload):
        logger.warning(
            "Refresh rejected",
            extra={"extra_data": {"reason": "token_already_revoked"}},
        )
        raise AuthenticationError("Authentication token has been revoked.")

    primary_membership = db.execute(
        select(Membership).where(Membership.user_id == user.id).order_by(Membership.created_at.asc())
    ).scalars().first()
    if primary_membership is not None:
        set_rls_org_context(db, primary_membership.organization_id)
        record_audit_log(
            db,
            organization_id=primary_membership.organization_id,
            actor_user_id=user.id,
            action="user.token_refreshed",
            resource_type="user",
            resource_id=str(user.id),
            request=request,
        )
        db.commit()

    return success_response(_build_auth_payload(user, db))


@router.post("/logout")
def logout(
    request: Request,
    body: LogoutRequest | None = Body(default=None),
    _: None = Depends(rate_limit_auth("logout")),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    ctx: OrgContext = Depends(resolve_org_context),
    db: Session = Depends(get_db),
):
    if credentials is not None and credentials.credentials:
        access_payload = decode_token(
            credentials.credentials,
            expected_type="access",
            check_revocation=False,
        )
        revoke_token_payload(access_payload)

    refresh_token_revoked = False
    refresh_token_status = "not_provided"
    if body is not None and body.refresh_token:
        try:
            refresh_payload = decode_token(
                body.refresh_token,
                expected_type="refresh",
                check_revocation=False,
            )
            if refresh_payload.get("sub") == str(ctx.user.id):
                revoke_token_payload(refresh_payload)
                refresh_token_revoked = True
                refresh_token_status = "revoked"
            else:
                refresh_token_status = "subject_mismatch"
                logger.warning(
                    "Logout ignored mismatched refresh token",
                    extra={"extra_data": {"reason": "subject_mismatch"}},
                )
        except AuthenticationError:
            refresh_token_status = "invalid_or_expired"
            logger.info(
                "Logout proceeded with invalid or expired refresh token",
                extra={"extra_data": {"reason": "invalid_or_expired"}},
            )

    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="user.logout",
        resource_type="user",
        resource_id=str(ctx.user.id),
        request=request,
        details={
            "refresh_token_revoked": refresh_token_revoked,
            "refresh_token_status": refresh_token_status,
        },
    )
    db.commit()
    return success_response(
        {
            "logged_out": True,
            "refresh_token_revoked": refresh_token_revoked,
        }
    )


@router.get("/me")
def me(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Membership, Organization)
        .join(Organization, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at.asc())
    )
    rows = db.execute(stmt).all()
    organizations = [
        OrganizationMembershipSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            plan_tier=org.plan_tier,
            role=membership.role,
        ).model_dump(mode="json")
        for membership, org in rows
    ]
    return success_response(
        {
            "user": UserSummary(
                id=user.id,
                email=user.email,
                full_name=user.full_name,
                avatar_url=user.avatar_url,
                is_active=user.is_active,
                created_at=user.created_at,
            ).model_dump(mode="json"),
            "organizations": organizations,
        }
    )
