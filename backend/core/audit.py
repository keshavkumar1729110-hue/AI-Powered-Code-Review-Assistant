"""Audit logging helper for security-sensitive actions."""

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from backend.db.models import AuditLog


def record_audit_log(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str,
    request: Request | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an immutable audit log entry inside the current DB transaction."""
    ip_address: str | None = None
    user_agent: str | None = None
    if request is not None:
        ip_address = request.client.host if request.client else None
        user_agent = request.headers.get("user-agent")

    entry = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        user_agent=user_agent,
        details_json=details,
    )
    db.add(entry)
    return entry
