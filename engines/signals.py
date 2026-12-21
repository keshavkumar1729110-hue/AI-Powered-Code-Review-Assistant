"""Unified RawSignal contract and shared source-snippet utilities across analysis engines."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.redaction import redact_secrets_in_text


class RawSignal(BaseModel):
    """Normalized signal emitted by deterministic static, AST, or security engines."""

    engine_name: str
    rule_id: str
    category: str
    title: str
    severity: Severity
    confidence: float = Field(ge=0.0, le=1.0)
    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    description: str
    impact: str
    evidence_source: EvidenceSourceType
    evidence_summary: str
    code_snippet: str | None = None
    cwe_id: str | None = None
    owasp_category: str | None = None
    verification_status: VerificationStatus = VerificationStatus.EVIDENCE_SUPPORTED
    metadata: dict[str, Any] = Field(default_factory=dict)


def extract_code_snippet(
    file_path: Path,
    start_line: int,
    end_line: int | None = None,
    context: int = 2,
    max_chars: int = 1200,
) -> str | None:
    """Safely extract line-numbered source snippet around a finding location."""
    try:
        lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    if not lines:
        return None

    target_end = end_line or start_line
    lo = max(1, start_line - context)
    hi = min(len(lines), target_end + context)
    rendered = [f"{ln:4d} | {lines[ln - 1]}" for ln in range(lo, hi + 1)]
    snippet = redact_secrets_in_text("\n".join(rendered))
    if len(snippet) > max_chars:
        snippet = snippet[: max_chars - 3] + "..."
    return snippet


def iter_python_files(project_root: Path) -> list[Path]:
    """Return sorted Python source files under project_root, skipping caches and virtualenvs."""
    ignored_dirs = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".pytest_cache", ".ruff_cache"}
    results: list[Path] = []
    for path in sorted(project_root.rglob("*.py")):
        if any(part in ignored_dirs for part in path.relative_to(project_root).parts):
            continue
        if path.is_file():
            results.append(path)
    return results
