"""Deterministic secret scanner (regex + Shannon entropy) with automatic evidence redaction."""

from pathlib import Path

from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.redaction import (
    PLACEHOLDER_PREFIXES,
    SECRET_PATTERNS,
    redact_secret,
    redact_secrets_in_text,
    shannon_entropy,
)
from engines.signals import RawSignal, iter_python_files


def scan_for_secrets(project_root: Path) -> list[RawSignal]:
    """Scan Python source files for hardcoded credentials and redact matched tokens."""
    signals: list[RawSignal] = []

    for py_file in iter_python_files(project_root):
        rel_path = py_file.relative_to(project_root).as_posix()
        lines = py_file.read_text(encoding="utf-8", errors="replace").splitlines()

        for line_no, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue

            for label, pattern, base_confidence in SECRET_PATTERNS:
                match = pattern.search(line)
                if not match:
                    continue

                matched_secret = match.group(1) if match.lastindex else match.group(0)
                lowered = matched_secret.lower()
                if any(lowered.startswith(prefix) for prefix in PLACEHOLDER_PREFIXES):
                    continue
                if match.lastindex and shannon_entropy(matched_secret) < 3.0:
                    continue

                masked = redact_secret(matched_secret)
                redacted_line = redact_secrets_in_text(line)

                signals.append(
                    RawSignal(
                        engine_name="secret_scanner",
                        rule_id="SEC-HARDCODED-SECRET",
                        category="secret_exposure",
                        title=f"Potential hardcoded credential ({label})",
                        severity=Severity.CRITICAL,
                        confidence=base_confidence,
                        file_path=rel_path,
                        start_line=line_no,
                        end_line=line_no,
                        description=(
                            f"Detected a potential {label.lower()} embedded directly in source code. "
                            "Credentials committed to source control can be leaked via repository history or logs."
                        ),
                        impact="Immediate credential compromise risk if code is shared or pushed.",
                        evidence_source=EvidenceSourceType.BANDIT,
                        evidence_summary=f"Secret pattern '{label}' matched ({masked}) at {rel_path}:{line_no}",
                        code_snippet=f"{line_no:4d} | {redacted_line}",
                        cwe_id="CWE-798",
                        owasp_category="A07:2021-Identification and Authentication Failures",
                        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                        metadata={"secret_type": label, "redacted_preview": masked},
                    )
                )
                break

    return signals
