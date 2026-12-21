"""Unit tests for Stage 5 AST context slicer, file viewer redaction, and Execution Visualizer."""

from pathlib import Path

import pytest

from ai.retrieval.context_slicer import read_redacted_source_file, retrieve_relevant_context
from backend.core.errors import BadRequestError
from backend.db.models import Finding, Severity, VerificationStatus
from engines.code_visualization.graph_builder import build_execution_visualization


def test_context_slicer_redacts_secrets_and_reports_truncation(tmp_path: Path) -> None:
    fake_secret = "AKIA" + "IOSFODNN7EXAMPLE"
    (tmp_path / "alpha.py").write_text(
        f'KEY = "{fake_secret}"\n'
        "def process_order(order_id):\n"
        "    return order_id * 2\n",
        encoding="utf-8",
    )
    (tmp_path / "beta.py").write_text(
        "\n".join(f"val_{i} = {i}" for i in range(120)) + "\n",
        encoding="utf-8",
    )

    bundle = retrieve_relevant_context(
        project_dir=tmp_path,
        query="Explain process_order",
        max_chars=250,
    )
    assert bundle.slices
    combined_text = "\n".join(s.excerpt for s in bundle.slices)
    assert fake_secret not in combined_text
    assert bundle.truncated is True
    assert "beta.py" in bundle.truncated_files


def test_read_redacted_source_file_blocks_traversal(tmp_path: Path) -> None:
    fake_secret = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"
    (tmp_path / "safe.py").write_text(f'TOKEN = "{fake_secret}"\n', encoding="utf-8")

    content, line_count = read_redacted_source_file(tmp_path, "safe.py")
    assert line_count == 1
    assert fake_secret not in content

    with pytest.raises(BadRequestError):
        read_redacted_source_file(tmp_path, "../outside.py")


def test_execution_visualizer_builds_call_graph_cfg_and_data_flow(tmp_path: Path) -> None:
    (tmp_path / "entry.py").write_text(
        "from worker import execute_cmd\n\n"
        "def handle(user_cmd):\n"
        "    if user_cmd:\n"
        "        cmd = user_cmd\n"
        "        return execute_cmd(cmd)\n"
        "    return None\n",
        encoding="utf-8",
    )
    (tmp_path / "worker.py").write_text(
        "import subprocess\n\n"
        "def execute_cmd(raw_cmd):\n"
        "    cleaned = raw_cmd\n"
        "    return subprocess.run(cleaned, shell=True)\n",
        encoding="utf-8",
    )

    finding = Finding(
        code="FIND-001",
        engine_name="bandit",
        category="security",
        title="shell=True",
        description="Command injection",
        impact="RCE",
        file_path="worker.py",
        start_line=5,
        end_line=5,
        severity=Severity.HIGH,
        confidence=0.9,
        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
        fingerprint_hash="xyz",
    )

    viz = build_execution_visualization(
        project_dir=tmp_path,
        findings=[finding],
        file_path="worker.py",
        function_name="execute_cmd",
    )

    assert len(viz["dependency_graph"]["nodes"]) == 2
    assert len(viz["dependency_graph"]["edges"]) == 1

    call_edges = viz["call_graph"]["edges"]
    assert any(
        e["source"] == "entry.py::handle" and e["target"] == "worker.py::execute_cmd"
        for e in call_edges
    )

    cfg = viz["cfg"]
    assert cfg is not None
    assert cfg["function_name"] == "execute_cmd"
    assert len(cfg["failure_path_node_ids"]) >= 1

    df = viz["data_flow"]
    assert df["supported"] is True
    assert any(e["kind"] == "sink_flow" and e["variable"] == "cleaned" for e in df["edges"])
