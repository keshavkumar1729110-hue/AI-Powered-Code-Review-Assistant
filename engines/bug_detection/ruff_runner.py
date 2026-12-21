"""Subprocess Ruff static-analysis runner normalized to RawSignal."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from backend.core.logging import get_logger
from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.signals import RawSignal, extract_code_snippet

logger = get_logger(__name__)

# Map Ruff rule codes we intentionally exclude when covered by AST/Bandit or pure formatting noise
_RUFF_SELECT = "E,W,F,B,BLE,S,SIM,UP"


def _resolve_ruff_binary() -> str | None:
    venv_candidate = Path(sys.executable).parent / ("ruff.exe" if sys.platform == "win32" else "ruff")
    if venv_candidate.exists():
        return str(venv_candidate)
    return shutil.which("ruff")


def _classify_ruff_rule(code: str) -> tuple[str, Severity, float, str | None]:
    """Map Ruff rule code to (category, severity, confidence, cwe_id)."""
    if code == "invalid-syntax":
        return ("syntax_error", Severity.HIGH, 1.0, None)
    if code.startswith("S"):
        # Security rules (flake8-bandit inside Ruff)
        high_sec = {"S102", "S103", "S105", "S106", "S107", "S301", "S307", "S324", "S501", "S602", "S608"}
        sev = Severity.HIGH if code in high_sec else Severity.MEDIUM
        return ("security", sev, 0.85, None)
    if code in {"B006", "B008", "B012", "B023", "F821", "F823", "F841", "BLE001"}:
        sev = Severity.HIGH if code == "F821" else Severity.MEDIUM
        return ("bug_risk", sev, 0.90, None)
    if code.startswith("F"):
        return ("code_quality", Severity.LOW, 0.92, None)
    if code.startswith(("B", "SIM")):
        return ("code_quality", Severity.LOW, 0.85, None)
    return ("style_or_lint", Severity.INFO, 0.90, None)


def run_ruff_analysis(project_root: Path, timeout_seconds: int = 30) -> list[RawSignal]:
    """Run Ruff in isolated mode against project_root and normalize findings to RawSignal."""
    ruff_bin = _resolve_ruff_binary()
    if not ruff_bin:
        logger.warning("Ruff binary not found; skipping Ruff static analysis.")
        return []

    cmd = [
        ruff_bin,
        "check",
        "--isolated",
        "--no-cache",
        "--output-format",
        "json",
        "--select",
        _RUFF_SELECT,
        ".",
    ]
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
        logger.warning("Ruff execution failed", extra={"extra_data": {"error": str(exc)}})
        return []

    if not proc.stdout.strip():
        return []

    try:
        items = json.loads(proc.stdout)
    except json.JSONDecodeError:
        logger.warning("Failed to decode Ruff JSON output")
        return []

    signals: list[RawSignal] = []
    for item in items:
        code = str(item.get("code") or "RUFF")
        # Avoid duplicating PY-BARE-EXCEPT (E722), PY-MUTABLE-DEFAULT (B006), or invalid-syntax (PY-SYNTAX)
        if code in {"invalid-syntax", "E722", "B006"}:
            continue

        raw_filename = str(item.get("filename") or "")
        try:
            rel_path = Path(raw_filename).resolve().relative_to(project_root.resolve()).as_posix()
        except ValueError:
            rel_path = Path(raw_filename).as_posix()

        # Skip S101 (use of assert) in pytest test modules
        is_test_file = Path(rel_path).name.startswith("test_") or "/tests/" in f"/{rel_path}"
        if code == "S101" and is_test_file:
            continue

        loc = item.get("location") or {}
        end_loc = item.get("end_location") or loc
        start_line = max(1, int(loc.get("row") or 1))
        end_line = max(start_line, int(end_loc.get("row") or start_line))
        message = str(item.get("message") or "Static analysis violation")

        category, severity, confidence, cwe_id = _classify_ruff_rule(code)
        abs_file = project_root / rel_path
        snippet = extract_code_snippet(abs_file, start_line, end_line)

        signals.append(
            RawSignal(
                engine_name="ruff",
                rule_id=f"RUFF-{code}",
                category=category,
                title=f"[{code}] {message}",
                severity=severity,
                confidence=confidence,
                file_path=rel_path,
                start_line=start_line,
                end_line=end_line,
                description=message,
                impact="Static defect or maintainability issue detected by Ruff AST/lint checks.",
                evidence_source=EvidenceSourceType.RUFF,
                evidence_summary=f"Ruff rule {code} triggered at {rel_path}:{start_line}",
                code_snippet=snippet,
                cwe_id=cwe_id,
                verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                metadata={"ruff_code": code, "url": item.get("url")},
            )
        )

    return signals
