"""Shared Pydantic schemas for the 8 logical review agents."""

from typing import Any

from pydantic import BaseModel, Field

from backend.db.models import EvidenceSourceType, Severity, VerificationStatus


class CandidateFinding(BaseModel):
    agent_name: str
    rule_id: str = "AI-REVIEW"
    category: str
    title: str = Field(min_length=3, max_length=300)
    severity: Severity
    confidence: float = Field(ge=0.0, le=1.0)
    file_path: str = Field(min_length=1)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    description: str = Field(min_length=1)
    impact: str = Field(min_length=1)
    evidence_source: EvidenceSourceType = EvidenceSourceType.LLM_TRACE
    evidence_summary: str = Field(min_length=1)
    code_snippet: str | None = None
    cwe_id: str | None = None
    owasp_category: str | None = None
    verification_status: VerificationStatus = VerificationStatus.DETECTED
    is_deterministic: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class TestGapItem(BaseModel):
    file_path: str
    function_name: str
    start_line: int
    end_line: int
    reason: str
    priority: str = "medium"


class ImpactReport(BaseModel):
    modules_count: int
    edges_count: int
    circular_dependencies: list[list[str]] = Field(default_factory=list)
    high_fan_in_modules: list[dict[str, Any]] = Field(default_factory=list)
    summary: str


class AgentPlan(BaseModel):
    run_bug: bool = True
    run_security: bool = True
    run_performance: bool = True
    run_quality: bool = True
    run_test: bool = True
    run_architecture: bool = True
    prioritized_files: list[str] = Field(default_factory=list)
    skipped_files: list[str] = Field(default_factory=list)
    token_budget: int = 40000


class ActiveReviewRule(BaseModel):
    id: str
    name: str
    description: str
    rule_type: str
    rule_payload: dict[str, Any] = Field(default_factory=dict)
    severity_override: Severity | None = None


class ActiveLearning(BaseModel):
    id: str
    pattern_summary: str
    rule_guidance: str
    scope: str = "repo"
    feedback_action: str | None = None
