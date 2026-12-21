"""Pydantic schemas for authentication and user/organization responses."""

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from backend.db.models import OrgRole


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    organization_name: str | None = Field(default=None, min_length=2, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr | None = None
    password: str | None = None
    provider: str | None = None
    code: str | None = None
    redirect_uri: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=10)


class UserSummary(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    avatar_url: str | None = None
    is_active: bool
    created_at: datetime


class OrganizationMembershipSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    plan_tier: str
    role: OrgRole


class AuthTokenPayload(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserSummary
    organizations: list[OrganizationMembershipSummary]
