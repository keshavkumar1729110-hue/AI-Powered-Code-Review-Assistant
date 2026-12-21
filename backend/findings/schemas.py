"""Standard Finding JSON Contract (Blueprint Section 5.2) with strict severity/confidence separation."""

from pydantic import BaseModel, Field

from backend.db.models import EvidenceSourceType, Severity, VerificationStatus


class EvidenceItemSchema(BaseModel):
    source: EvidenceSourceType
    summary: str = Field(min_length=1)
    code_snippet: str | None = None


class SuggestedFixSummarySchema(BaseModel):
    diff: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    requires_approval: bool = True


class VerificationSummarySchema(BaseModel):
    status: VerificationStatus = VerificationStatus.DETECTED
    test_case: str | None = None
    sandbox_duration_ms: int | None = Field(default=None, ge=0)


class StandardFindingSchema(BaseModel):
    """Canonical finding contract validated before persistence or UI rendering."""

    id: str = Field(min_length=1, max_length=64)
    engine: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    severity: Severity
    confidence: float = Field(ge=0.0, le=1.0)
    file: str = Field(min_length=1, max_length=1024)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    description: str = Field(min_length=1)
    evidence: list[EvidenceItemSchema] = Field(min_length=1)
    impact: str = Field(min_length=1)
    suggested_fix: SuggestedFixSummarySchema | None = None
    verification: VerificationSummarySchema = Field(default_factory=VerificationSummarySchema)
