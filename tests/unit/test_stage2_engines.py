"""Unit tests for Stage 2 Python AST, Ruff, Bandit, secret scanner, deduplication, and zip ingestion."""

import io
import zipfile
from pathlib import Path

import pytest
from starlette.datastructures import UploadFile

from backend.core.errors import BadRequestError
from backend.db.models import EvidenceSourceType, Severity
from backend.findings.service import compute_quality_score, deduplicate_and_merge_signals
from backend.repositories.ingestion import ingest_uploaded_files
from engines.bug_detection.ruff_runner import run_ruff_analysis
from engines.code_parser.python_ast import parse_python_project
from engines.security_analysis.bandit_runner import run_bandit_analysis
from engines.security_analysis.secret_scanner import scan_for_secrets
from engines.signals import RawSignal


def test_python_ast_detects_syntax_error_and_structural_bugs(tmp_path: Path) -> None:
    bad_syntax = tmp_path / "broken.py"
    bad_syntax.write_text("def broken(:\n    pass\n", encoding="utf-8")

    buggy = tmp_path / "logic.py"
    buggy.write_text(
        "def append_item(val, items=[]):\n"
        "    try:\n"
        "        items.append(val)\n"
        "    except:\n"
        "        pass\n"
        "    mapping = {'a': 1, 'a': 2}\n"
        "    return items, mapping\n",
        encoding="utf-8",
    )

    summaries, signals = parse_python_project(tmp_path)
    assert len(summaries) == 2

    broken_summary = next(s for s in summaries if s.file_path == "broken.py")
    assert broken_summary.syntax_valid is False

    logic_summary = next(s for s in summaries if s.file_path == "logic.py")
    assert logic_summary.syntax_valid is True
    assert "append_item" in logic_summary.functions

    rule_ids = {sig.rule_id for sig in signals}
    assert {"PY-SYNTAX", "PY-MUTABLE-DEFAULT", "PY-BARE-EXCEPT", "PY-DUPLICATE-DICT-KEY"}.issubset(rule_ids)


def test_ruff_and_bandit_and_secret_scanner_on_sample_code(tmp_path: Path) -> None:
    sample = tmp_path / "vulnerable.py"
    fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
    sample.write_text(
        "import subprocess\n"
        f"AWS_KEY = '{fake_aws}'\n\n"
        "def run_cmd(user_input):\n"
        "    unused_var = 42\n"
        "    subprocess.run(user_input, shell=True)\n"
        "    return unknown_symbol\n",
        encoding="utf-8",
    )

    ruff_signals = run_ruff_analysis(tmp_path)
    bandit_signals = run_bandit_analysis(tmp_path)
    secret_signals = scan_for_secrets(tmp_path)

    ruff_rules = {s.rule_id for s in ruff_signals}
    assert "RUFF-F821" in ruff_rules or "RUFF-F841" in ruff_rules

    bandit_rules = {s.rule_id for s in bandit_signals}
    assert "BANDIT-B602" in bandit_rules
    assert any(s.cwe_id == "CWE-78" for s in bandit_signals)

    assert len(secret_signals) == 1
    sec = secret_signals[0]
    assert sec.severity == Severity.CRITICAL
    assert fake_aws not in (sec.code_snippet or "")
    assert fake_aws not in sec.evidence_summary


def test_deduplicate_merges_overlapping_signals_preserving_evidence() -> None:
    s1 = RawSignal(
        engine_name="ruff",
        rule_id="RUFF-S602",
        category="security",
        title="subprocess call with shell=True",
        severity=Severity.MEDIUM,
        confidence=0.85,
        file_path="app.py",
        start_line=10,
        end_line=10,
        description="shell=True",
        impact="Command injection",
        evidence_source=EvidenceSourceType.RUFF,
        evidence_summary="Ruff S602 triggered",
    )
    s2 = RawSignal(
        engine_name="bandit",
        rule_id="BANDIT-B602",
        category="security",
        title="subprocess popen with shell equals true",
        severity=Severity.HIGH,
        confidence=0.90,
        file_path="app.py",
        start_line=10,
        end_line=10,
        description="Command injection risk",
        impact="Remote code execution",
        evidence_source=EvidenceSourceType.BANDIT,
        evidence_summary="Bandit B602 triggered",
        cwe_id="CWE-78",
        owasp_category="A03:2021-Injection",
    )
    merged = deduplicate_and_merge_signals([s1, s2])
    assert len(merged) == 1
    finding = merged[0]
    assert finding.severity == Severity.HIGH
    assert finding.confidence == 0.90
    assert finding.cwe_id == "CWE-78"
    assert len(finding.evidence_items) == 2
    assert compute_quality_score(merged, file_count=1) < 100.0


@pytest.mark.anyio
async def test_ingest_rejects_zip_slip_and_non_python_archives(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../escape.py", "print('evil')\n")
    buf.seek(0)
    malicious_upload = UploadFile(filename="evil.zip", file=buf)

    with pytest.raises(BadRequestError, match="traversal|Zip-slip"):
        await ingest_uploaded_files(
            [malicious_upload],
            tmp_path / "out1",
            max_upload_bytes=10 * 1024 * 1024,
        )

    empty_buf = io.BytesIO()
    with zipfile.ZipFile(empty_buf, "w") as zf:
        zf.writestr("README.md", "# No Python here\n")
    empty_buf.seek(0)
    no_py_upload = UploadFile(filename="docs.zip", file=empty_buf)

    with pytest.raises(BadRequestError, match="No Python"):
        await ingest_uploaded_files(
            [no_py_upload],
            tmp_path / "out2",
            max_upload_bytes=10 * 1024 * 1024,
        )
