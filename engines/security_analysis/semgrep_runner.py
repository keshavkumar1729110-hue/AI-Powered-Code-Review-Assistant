"""Optional Semgrep SAST subprocess runner (gracefully skips if CLI is not installed)."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from backend.core.logging import get_logger
from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.signals import RawSignal, extract_code_snippet

logger = get_logger(__name__)

_SEMGREP_SEV = {
    "ERROR": Severity.HIGH,
    "WARNING": Severity.MEDIUM,
    "INFO": Severity.LOW,
}


DEFAULT_CACHED_RULES_PATH = Path("/home/sentinel/.semgrep/rules/p-python.yml")


def _semgrep_env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("SEMGREP_SEND_METRICS", "off")
    env.setdefault("SEMGREP_ENABLE_VERSION_CHECK", "0")
    home_val = env.get("HOME", "")
    if not home_val or home_val == "/nonexistent" or not os.access(home_val, os.W_OK):
        env["HOME"] = tempfile.gettempdir()
    return env


def _resolve_semgrep_config() -> tuple[str | None, bool]:
    """Return (config_target, is_offline_local) preferring pre-cached rules in air-gapped workers."""
    configured = os.environ.get("SEMGREP_RULES_PATH", "").strip()
    if configured:
        cfg_path = Path(configured)
        if cfg_path.is_file():
            return str(cfg_path), True
        logger.warning(
            "Configured SEMGREP_RULES_PATH does not exist",
            extra={"extra_data": {"semgrep_rules_path": configured}},
        )

    if DEFAULT_CACHED_RULES_PATH.is_file():
        return str(DEFAULT_CACHED_RULES_PATH), True

    offline_mode = os.environ.get("SEMGREP_OFFLINE", "").strip().lower() in {"1", "true", "yes"}
    if offline_mode:
        return None, True

    return "p/python", False


def run_semgrep_analysis(project_root: Path, timeout_seconds: int = 45) -> list[RawSignal]:
    """Run Semgrep CLI when available; return empty list cleanly if unavailable."""
    semgrep_bin = shutil.which("semgrep")
    if not semgrep_bin:
        return []

    config_target, _is_offline = _resolve_semgrep_config()
    if config_target is None:
        logger.warning(
            "Semgrep offline mode enabled without pre-cached rules; skipping registry fetch"
        )
        return []

    cmd = [
        semgrep_bin,
        "--config",
        config_target,
        "--json",
        "--quiet",
        "--metrics=off",
        "--disable-version-check",
        "--no-git-ignore",
        ".",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(project_root),
            env=_semgrep_env(),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("Semgrep execution failed", extra={"extra_data": {"error": str(exc)}})
        return []

    if proc.returncode != 0 and not proc.stdout.strip():
        logger.warning(
            "Semgrep exited with non-zero status and empty output",
            extra={
                "extra_data": {
                    "returncode": proc.returncode,
                    "stderr": (proc.stderr or "").strip()[:1000],
                }
            },
        )
        return []

    if not proc.stdout.strip():
        if proc.stderr and proc.stderr.strip():
            logger.debug(
                "Semgrep returned empty stdout with stderr",
                extra={"extra_data": {"stderr": proc.stderr.strip()[:500]}},
            )
        return []

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        logger.warning(
            "Semgrep produced invalid JSON output",
            extra={
                "extra_data": {
                    "error": str(exc),
                    "returncode": proc.returncode,
                    "stderr": (proc.stderr or "").strip()[:500],
                }
            },
        )
        return []

    signals: list[RawSignal] = []
    for res in payload.get("results", []):
        rel_path = Path(str(res.get("path") or "")).as_posix().lstrip("./")
        start_line = max(1, int((res.get("start") or {}).get("line") or 1))
        end_line = max(start_line, int((res.get("end") or {}).get("line") or start_line))
        extra = res.get("extra") or {}
        meta = extra.get("metadata") or {}
        cwe_list = meta.get("cwe") or []
        owasp_list = meta.get("owasp") or []

        signals.append(
            RawSignal(
                engine_name="semgrep",
                rule_id=f"SEMGREP-{res.get('check_id', 'RULE')}",
                category="security",
                title=str(extra.get("message") or res.get("check_id") or "Semgrep rule match")[:200],
                severity=_SEMGREP_SEV.get(str(extra.get("severity", "WARNING")).upper(), Severity.MEDIUM),
                confidence=0.85,
                file_path=rel_path,
                start_line=start_line,
                end_line=end_line,
                description=str(extra.get("message") or "Semgrep rule violation"),
                impact="Potential security or correctness issue detected by Semgrep rule.",
                evidence_source=EvidenceSourceType.SEMGREP,
                evidence_summary=f"Semgrep check '{res.get('check_id')}' matched at {rel_path}:{start_line}",
                code_snippet=extract_code_snippet(project_root / rel_path, start_line, end_line),
                cwe_id=str(cwe_list[0]).split(":")[0] if cwe_list else None,
                owasp_category=str(owasp_list[0]) if owasp_list else None,
                verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
            )
        )
    return signals
