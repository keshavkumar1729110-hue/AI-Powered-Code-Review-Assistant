"""Finding deduplication, evidence merging, fingerprinting, and quality scoring."""

import hashlib
from dataclasses import dataclass, field

from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.redaction import redact_secrets_in_text
from engines.signals import RawSignal

_SEVERITY_RANK: dict[Severity, int] = {
    Severity.INFO: 1,
    Severity.LOW: 2,
    Severity.MEDIUM: 3,
    Severity.HIGH: 4,
    Severity.CRITICAL: 5,
}

_SEVERITY_PENALTY: dict[Severity, float] = {
    Severity.CRITICAL: 18.0,
    Severity.HIGH: 10.0,
    Severity.MEDIUM: 4.5,
    Severity.LOW: 1.5,
    Severity.INFO: 0.3,
}

# Normalize cross-engine overlapping rules into shared root-cause keys
_SEMANTIC_GROUP_MAP: dict[str, str] = {
    "RUFF-S105": "hardcoded_secret",
    "RUFF-S106": "hardcoded_secret",
    "RUFF-S107": "hardcoded_secret",
    "BANDIT-B105": "hardcoded_secret",
    "BANDIT-B106": "hardcoded_secret",
    "BANDIT-B107": "hardcoded_secret",
    "SEC-HARDCODED-SECRET": "hardcoded_secret",
    "RUFF-S602": "subprocess_shell_true",
    "BANDIT-B602": "subprocess_shell_true",
    "RUFF-S603": "subprocess_untrusted",
    "BANDIT-B603": "subprocess_untrusted",
    "RUFF-S307": "unsafe_eval",
    "BANDIT-B307": "unsafe_eval",
    "RUFF-S301": "unsafe_pickle",
    "BANDIT-B301": "unsafe_pickle",
    "RUFF-S324": "weak_hash",
    "BANDIT-B324": "weak_hash",
    "RUFF-S110": "try_except_pass",
    "BANDIT-B110": "try_except_pass",
    "RUFF-S506": "unsafe_yaml_load",
    "BANDIT-B506": "unsafe_yaml_load",
}


@dataclass
class MergedEvidence:
    source_type: EvidenceSourceType
    summary: str
    code_snippet: str | None
    metadata_json: dict


@dataclass
class MergedFinding:
    code: str
    engine_name: str
    category: str
    title: str
    description: str
    impact: str
    file_path: str
    start_line: int
    end_line: int
    severity: Severity
    confidence: float
    verification_status: VerificationStatus
    cwe_id: str | None
    owasp_category: str | None
    fingerprint_hash: str
    evidence_items: list[MergedEvidence] = field(default_factory=list)


def _semantic_key(signal: RawSignal) -> str:
    return _SEMANTIC_GROUP_MAP.get(signal.rule_id, signal.rule_id)


def _compute_fingerprint(file_path: str, start_line: int, semantic_key: str) -> str:
    raw = f"{file_path}:{start_line}:{semantic_key}".encode()
    return hashlib.sha256(raw).hexdigest()


def deduplicate_and_merge_signals(signals: list[RawSignal]) -> list[MergedFinding]:
    """Merge overlapping signals by (file_path, start_line, semantic_key) without losing evidence."""
    grouped: dict[tuple[str, int, str], list[RawSignal]] = {}
    for sig in signals:
        key = (sig.file_path, sig.start_line, _semantic_key(sig))
        grouped.setdefault(key, []).append(sig)

    merged_list: list[MergedFinding] = []
    # Sort deterministically by severity descending, then file_path and line
    sorted_groups = sorted(
        grouped.items(),
        key=lambda kv: (
            -max(_SEVERITY_RANK[s.severity] for s in kv[1]),
            kv[0][0],
            kv[0][1],
        ),
    )

    for idx, ((file_path, start_line, sem_key), group) in enumerate(sorted_groups, start=1):
        # Prefer secret_scanner or bandit for security descriptions, otherwise highest confidence
        primary = max(
            group,
            key=lambda s: (
                _SEVERITY_RANK[s.severity],
                1 if s.engine_name in {"secret_scanner", "bandit", "code_parser"} else 0,
                s.confidence,
            ),
        )
        max_sev = max((s.severity for s in group), key=lambda sv: _SEVERITY_RANK[sv])
        max_conf = round(max(s.confidence for s in group), 2)
        cwe_id = next((s.cwe_id for s in group if s.cwe_id), None)
        owasp = next((s.owasp_category for s in group if s.owasp_category), None)
        end_line = max(s.end_line for s in group)

        seen_summaries: set[tuple[str, str]] = set()
        evidence_items: list[MergedEvidence] = []
        for s in group:
            ev_key = (s.evidence_source.value, s.evidence_summary)
            if ev_key in seen_summaries:
                continue
            seen_summaries.add(ev_key)
            evidence_items.append(
                MergedEvidence(
                    source_type=s.evidence_source,
                    summary=redact_secrets_in_text(s.evidence_summary),
                    code_snippet=redact_secrets_in_text(s.code_snippet) if s.code_snippet else None,
                    metadata_json={"engine": s.engine_name, "rule_id": s.rule_id, **s.metadata},
                )
            )

        engine_label = "+".join(sorted({s.engine_name for s in group}))
        merged_list.append(
            MergedFinding(
                code=f"FIND-{idx:03d}",
                engine_name=engine_label,
                category=primary.category,
                title=redact_secrets_in_text(primary.title),
                description=redact_secrets_in_text(primary.description),
                impact=primary.impact,
                file_path=file_path,
                start_line=start_line,
                end_line=end_line,
                severity=max_sev,
                confidence=max_conf,
                verification_status=primary.verification_status,
                cwe_id=cwe_id,
                owasp_category=owasp,
                fingerprint_hash=_compute_fingerprint(file_path, start_line, sem_key),
                evidence_items=evidence_items,
            )
        )

    return merged_list


def compute_quality_score(findings: list[MergedFinding], file_count: int) -> float:
    """Compute transparent 0-100 quality score based on finding severities and project size."""
    if not findings:
        return 100.0
    total_penalty = sum(_SEVERITY_PENALTY[f.severity] for f in findings)
    scale = max(1.0, min(3.0, file_count / 3.0))
    normalized_penalty = total_penalty / scale
    score = max(0.0, min(100.0, 100.0 - normalized_penalty))
    return round(score, 2)
