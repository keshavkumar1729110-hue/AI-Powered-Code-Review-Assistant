"""Verification Agent: adversarial gatekeeper preventing duplicates and unsupported claims."""

import hashlib
from dataclasses import dataclass

from ai.agents.schemas import CandidateFinding
from backend.db.models import EvidenceSourceType, VerificationStatus
from backend.findings.service import _SEVERITY_RANK, MergedEvidence, MergedFinding, _semantic_key
from engines.redaction import redact_secrets_in_text
from engines.signals import RawSignal


@dataclass
class VerificationResult:
    verified_findings: list[MergedFinding]
    rejected_candidates: list[dict]


class VerificationAgent:
    """Validates candidate findings against source bounds, evidence rules, and duplicates."""

    name = "verification_agent"

    def verify_and_merge(
        self,
        *,
        candidates: list[CandidateFinding],
        file_line_counts: dict[str, int],
    ) -> VerificationResult:
        accepted: list[CandidateFinding] = []
        rejected: list[dict] = []

        for cand in candidates:
            # 1. Grounded file existence check
            if cand.file_path not in file_line_counts:
                rejected.append(
                    {
                        "title": cand.title,
                        "agent": cand.agent_name,
                        "reason": f"Referenced file '{cand.file_path}' does not exist in project.",
                    }
                )
                continue

            # 2. Grounded line bounds check
            max_lines = max(1, file_line_counts[cand.file_path])
            if cand.start_line < 1 or cand.start_line > max_lines:
                rejected.append(
                    {
                        "title": cand.title,
                        "agent": cand.agent_name,
                        "reason": (
                            f"Line {cand.start_line} is outside '{cand.file_path}' "
                            f"(1..{max_lines})."
                        ),
                    }
                )
                continue

            # 3. Evidence completeness check (never suppress deterministic findings, require evidence for AI)
            if not cand.is_deterministic and (
                len(cand.evidence_summary.strip()) < 10 or not cand.code_snippet
            ):
                rejected.append(
                    {
                        "title": cand.title,
                        "agent": cand.agent_name,
                        "reason": "AI candidate lacked concrete source snippet or grounded evidence summary.",
                    }
                )
                continue

            accepted.append(cand)

        # 4. Deduplicate across all accepted candidates by (file_path, start_line, semantic_key)
        grouped: dict[tuple[str, int, str], list[CandidateFinding]] = {}
        for cand in accepted:
            if cand.is_deterministic:
                dummy = RawSignal(
                    engine_name=cand.agent_name,
                    rule_id=cand.rule_id,
                    category=cand.category,
                    title=cand.title,
                    severity=cand.severity,
                    confidence=cand.confidence,
                    file_path=cand.file_path,
                    start_line=cand.start_line,
                    end_line=cand.end_line,
                    description=cand.description,
                    impact=cand.impact,
                    evidence_source=cand.evidence_source,
                    evidence_summary=cand.evidence_summary,
                )
                sem = _semantic_key(dummy)
            else:
                norm_title = " ".join(cand.title.lower().split())[:64]
                sem = f"ai:{cand.category.lower()}:{norm_title}"
            key = (cand.file_path, cand.start_line, sem)
            grouped.setdefault(key, []).append(cand)

        sorted_groups = sorted(
            grouped.items(),
            key=lambda kv: (
                -max(_SEVERITY_RANK[c.severity] for c in kv[1]),
                kv[0][0],
                kv[0][1],
            ),
        )

        merged: list[MergedFinding] = []
        for idx, ((file_path, start_line, sem_key), group) in enumerate(sorted_groups, start=1):
            primary = max(
                group,
                key=lambda c: (
                    _SEVERITY_RANK[c.severity],
                    1 if c.is_deterministic else 0,
                    c.confidence,
                ),
            )
            max_sev = max((c.severity for c in group), key=lambda s: _SEVERITY_RANK[s])
            max_conf = round(max(c.confidence for c in group), 2)
            end_line = min(file_line_counts[file_path], max(c.end_line for c in group))
            cwe_id = next((c.cwe_id for c in group if c.cwe_id), None)
            owasp = next((c.owasp_category for c in group if c.owasp_category), None)

            # Promote verification status cleanly: deterministic/snippet-backed -> evidence_supported,
            # pure AI-only -> detected (until reproduced in sandbox in Stage 4)
            any_det = any(c.is_deterministic for c in group)
            ver_status = (
                VerificationStatus.EVIDENCE_SUPPORTED
                if any_det
                else VerificationStatus.DETECTED
            )

            seen_ev: set[tuple[str, str]] = set()
            ev_items: list[MergedEvidence] = []
            for c in group:
                summary_clean = redact_secrets_in_text(c.evidence_summary)
                ev_key = (c.evidence_source.value, summary_clean)
                if ev_key in seen_ev:
                    continue
                seen_ev.add(ev_key)
                ev_items.append(
                    MergedEvidence(
                        source_type=c.evidence_source if isinstance(c.evidence_source, EvidenceSourceType) else EvidenceSourceType.LLM_TRACE,
                        summary=summary_clean,
                        code_snippet=redact_secrets_in_text(c.code_snippet) if c.code_snippet else None,
                        metadata_json={"agent": c.agent_name, "rule_id": c.rule_id, **c.metadata},
                    )
                )

            fingerprint = hashlib.sha256(
                f"{file_path}:{start_line}:{sem_key}".encode()
            ).hexdigest()
            engine_label = "+".join(sorted({c.agent_name for c in group}))

            merged.append(
                MergedFinding(
                    code=f"FIND-{idx:03d}",
                    engine_name=engine_label,
                    category=primary.category,
                    title=redact_secrets_in_text(primary.title),
                    description=redact_secrets_in_text(primary.description),
                    impact=primary.impact,
                    file_path=file_path,
                    start_line=start_line,
                    end_line=max(start_line, end_line),
                    severity=max_sev,
                    confidence=max_conf,
                    verification_status=ver_status,
                    cwe_id=cwe_id,
                    owasp_category=owasp,
                    fingerprint_hash=fingerprint,
                    evidence_items=ev_items,
                )
            )

        return VerificationResult(verified_findings=merged, rejected_candidates=rejected)
