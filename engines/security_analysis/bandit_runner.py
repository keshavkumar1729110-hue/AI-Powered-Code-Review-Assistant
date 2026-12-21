"""Subprocess Bandit SAST runner normalized to RawSignal with CWE/OWASP mapping."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from backend.core.logging import get_logger
from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.signals import RawSignal, extract_code_snippet

logger = get_logger(__name__)

_SEVERITY_MAP = {
    "HIGH": Severity.HIGH,
    "MEDIUM": Severity.MEDIUM,
    "LOW": Severity.LOW,
}

_CONFIDENCE_MAP = {
    "HIGH": 0.90,
    "MEDIUM": 0.72,
    "LOW": 0.50,
}

_CWE_TO_OWASP = {
    "78": "A03:2021-Injection",
    "89": "A03:2021-Injection",
    "94": "A03:2021-Injection",
    "259": "A07:2021-Identification and Authentication Failures",
    "327": "A02:2021-Cryptographic Failures",
    "330": "A02:2021-Cryptographic Failures",
    "377": "A01:2021-Broken Access Control",
    "502": "A08:2021-Software and Data Integrity Failures",
    "605": "A05:2021-Security Misconfiguration",
    "798": "A07:2021-Identification and Authentication Failures",
}


def _resolve_bandit_binary() -> str | None:
    venv_candidate = Path(sys.executable).parent / (
        "bandit.exe" if sys.platform == "win32" else "bandit"
    )
    if venv_candidate.exists():
        return str(venv_candidate)
    return shutil.which("bandit")


def run_bandit_analysis(project_root: Path, timeout_seconds: int = 30) -> list[RawSignal]:
    """Run Bandit recursively over project_root and normalize findings to RawSignal."""
    bandit_bin = _resolve_bandit_binary()
    if not bandit_bin:
        logger.warning("Bandit binary not found; skipping Bandit SAST analysis.")
        return []

    cmd = [bandit_bin, "-r", ".", "-f", "json", "-q"]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(project_root),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("Bandit execution failed", extra={"extra_data": {"error": str(exc)}})
        return []

    if not proc.stdout.strip():
        return []

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        logger.warning("Failed to decode Bandit JSON output")
        return []

    signals: list[RawSignal] = []
    for issue in payload.get("results", []):
        raw_filename = str(issue.get("filename") or "")
        rel_path = Path(raw_filename).as_posix().lstrip("./")
        line_range = issue.get("line_range") or []
        start_line = max(1, int(issue.get("line_number") or (line_range[0] if line_range else 1)))
        end_line = max(start_line, int(line_range[-1] if line_range else start_line))

        test_id = str(issue.get("test_id") or "B000")
        is_test_file = Path(rel_path).name.startswith("test_") or "/tests/" in f"/{rel_path}"
        if test_id == "B101" and is_test_file:
            continue
        test_name = str(issue.get("test_name") or "security_issue")
        issue_text = str(issue.get("issue_text") or "Potential security vulnerability")

        cwe_obj = issue.get("issue_cwe") or {}
        cwe_num = str(cwe_obj.get("id") or "")
        cwe_id = f"CWE-{cwe_num}" if cwe_num else None
        owasp = _CWE_TO_OWASP.get(cwe_num, "A05:2021-Security Misconfiguration")

        sev = _SEVERITY_MAP.get(str(issue.get("issue_severity", "MEDIUM")).upper(), Severity.MEDIUM)
        conf = _CONFIDENCE_MAP.get(str(issue.get("issue_confidence", "MEDIUM")).upper(), 0.72)

        abs_file = project_root / rel_path
        snippet = extract_code_snippet(abs_file, start_line, end_line) or issue.get("code")

        signals.append(
            RawSignal(
                engine_name="bandit",
                rule_id=f"BANDIT-{test_id}",
                category="security",
                title=f"[{test_id}] {issue_text[:180]}",
                severity=sev,
                confidence=conf,
                file_path=rel_path,
                start_line=start_line,
                end_line=end_line,
                description=f"{issue_text} (Bandit check: {test_name}).",
                impact="Potential security weakness flagged by deterministic Python AST SAST inspection.",
                evidence_source=EvidenceSourceType.BANDIT,
                evidence_summary=f"Bandit {test_id} ({test_name}) matched at {rel_path}:{start_line}",
                code_snippet=snippet,
                cwe_id=cwe_id,
                owasp_category=owasp,
                verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                metadata={"test_id": test_id, "test_name": test_name, "more_info": issue.get("more_info")},
            )
        )

    return signals
