"""Shared base helpers for specialist LLM + deterministic hybrid agents."""

from pathlib import Path
from typing import Any

from ai.agents.schemas import CandidateFinding
from ai.model_router.provider import ModelRouter, ModelTier
from ai.prompts.security import build_hardened_system_prompt, wrap_untrusted_code
from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.signals import RawSignal, extract_code_snippet


def signals_to_candidates(signals: list[RawSignal], agent_name: str) -> list[CandidateFinding]:
    """Convert deterministic RawSignals into protected CandidateFindings."""
    return [
        CandidateFinding(
            agent_name=agent_name,
            rule_id=s.rule_id,
            category=s.category,
            title=s.title,
            severity=s.severity,
            confidence=s.confidence,
            file_path=s.file_path,
            start_line=s.start_line,
            end_line=s.end_line,
            description=s.description,
            impact=s.impact,
            evidence_source=s.evidence_source,
            evidence_summary=s.evidence_summary,
            code_snippet=s.code_snippet,
            cwe_id=s.cwe_id,
            owasp_category=s.owasp_category,
            verification_status=s.verification_status,
            is_deterministic=True,
            metadata=s.metadata,
        )
        for s in signals
    ]


def run_llm_specialist(
    *,
    router: ModelRouter,
    agent_name: str,
    role_instruction: str,
    files_map: dict[str, str],
    signals_context: list[dict[str, Any]],
    project_root: Path,
    tier: ModelTier = "reasoning",
    guidelines_context: str = "",
) -> list[CandidateFinding]:
    """Execute a specialist LLM pass over nonce-delimited redacted code and parse CandidateFindings."""
    if not router.is_llm_active or not files_map:
        return []

    nonce, wrapped_code = wrap_untrusted_code(files_map)
    system_prompt = build_hardened_system_prompt(role_instruction, nonce)
    guidelines_block = f"{guidelines_context}\n\n" if guidelines_context.strip() else ""
    user_prompt = (
        "Analyze the untrusted Python source files below and deterministic signals.\n"
        "Return JSON with shape: "
        '{"findings": [{"category": "...", "title": "...", "severity": "critical|high|medium|low|info", '
        '"confidence": 0.0-1.0, "file_path": "...", "start_line": 1, "end_line": 1, '
        '"description": "...", "impact": "...", "evidence_summary": "...", '
        '"cwe_id": null, "owasp_category": null}]}\n\n'
        f"{guidelines_block}"
        f"Deterministic signals summary: {signals_context[:25]}\n\n"
        f"{wrapped_code}"
    )

    resp = router.invoke_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        tier=tier,
        max_tokens=1400,
    )
    parsed = resp.parsed_json or {}
    raw_items = parsed.get("findings")
    if not isinstance(raw_items, list):
        return []

    candidates: list[CandidateFinding] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        try:
            file_path = str(item.get("file_path") or "")
            start_line = max(1, int(item.get("start_line") or 1))
            end_line = max(start_line, int(item.get("end_line") or start_line))
            sev_raw = str(item.get("severity") or "medium").lower()
            sev = Severity(sev_raw) if sev_raw in {s.value for s in Severity} else Severity.MEDIUM
            snippet = extract_code_snippet(project_root / file_path, start_line, end_line)
            candidates.append(
                CandidateFinding(
                    agent_name=agent_name,
                    rule_id=f"AI-{agent_name.upper()}",
                    category=str(item.get("category") or "bug_risk"),
                    title=str(item.get("title") or "AI finding")[:300],
                    severity=sev,
                    confidence=min(1.0, max(0.0, float(item.get("confidence") or 0.7))),
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    description=str(item.get("description") or ""),
                    impact=str(item.get("impact") or ""),
                    evidence_source=EvidenceSourceType.LLM_TRACE,
                    evidence_summary=str(item.get("evidence_summary") or ""),
                    code_snippet=snippet,
                    cwe_id=item.get("cwe_id"),
                    owasp_category=item.get("owasp_category"),
                    verification_status=VerificationStatus.DETECTED,
                    is_deterministic=False,
                )
            )
        except (ValueError, TypeError):
            continue
    return candidates
