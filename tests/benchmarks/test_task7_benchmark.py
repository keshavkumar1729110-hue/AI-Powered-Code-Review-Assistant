"""Reproducibility and dataset integrity tests for the Task 7 Sentinel AI benchmark."""

import tempfile
from pathlib import Path

from ai.agents.pipeline import run_multi_agent_pipeline
from ai.cache import AnalysisCache
from engines.bug_detection.ruff_runner import run_ruff_analysis
from engines.code_parser.dependency_graph import build_dependency_graph
from engines.code_parser.python_ast import parse_python_project
from engines.code_parser.treesitter_parser import parse_with_treesitter
from engines.code_quality.complexity import run_code_quality_analysis
from engines.performance.static_perf import run_static_performance_analysis
from engines.security_analysis.bandit_runner import run_bandit_analysis
from engines.security_analysis.secret_scanner import scan_for_secrets
from tests.benchmarks.dataset import build_benchmark_corpus
from tests.benchmarks.runner import _materialize_case


def test_task7_corpus_has_complete_provenance_and_coverage() -> None:
    corpus = build_benchmark_corpus()
    assert len(corpus) >= 32
    suites = {c.suite for c in corpus}
    assert {
        "bug",
        "logic",
        "syntax_runtime",
        "security",
        "quality",
        "performance",
        "duplication",
        "dependency",
        "ai_provenance",
        "multilingual",
    }.issubset(suites)

    valid_origins = {"human_written", "ai_generated", "mixed_ai_human"}
    valid_sevs = {"critical", "high", "medium", "low", "info"}
    for case in corpus:
        assert case.provenance_origin in valid_origins
        assert case.provenance_notes.strip()
        assert case.files
        for exp in case.expected_findings:
            assert exp.severity in valid_sevs
            assert exp.file_path in case.files


def test_task7_pipeline_reproducibility_across_runs() -> None:
    corpus = {c.case_id: c for c in build_benchmark_corpus()}
    subset_ids = ("TC-001", "TC-007", "TC-011", "TC-014", "TC-019", "TC-021", "TC-029", "TC-032")

    def _run_once(case_id: str) -> tuple[float, list[tuple[str, str, int, str]]]:
        case = corpus[case_id]
        with tempfile.TemporaryDirectory(prefix=f"repro_{case_id}_") as tmp:
            root = Path(tmp)
            _materialize_case(case, root)
            parsed, ast_sigs = parse_python_project(root)
            ts = parse_with_treesitter(root)
            graph = build_dependency_graph(parsed)
            sigs = (
                ast_sigs
                + run_ruff_analysis(root)
                + run_bandit_analysis(root)
                + scan_for_secrets(root)
                + run_static_performance_analysis(root)
                + run_code_quality_analysis(root)[0]
            )
            out = run_multi_agent_pipeline(
                project_root=root,
                parsed_files=parsed,
                ts_analyses=ts,
                dep_graph=graph,
                raw_signals=sigs,
                cache=AnalysisCache(),
            )
            sig = [
                (f.file_path, f.category, f.start_line, f.severity.value)
                for f in out.verified_findings
            ]
            return out.quality_score, sig

    for cid in subset_ids:
        run_a = _run_once(cid)
        run_b = _run_once(cid)
        assert run_a == run_b, f"Non-deterministic output detected on {cid}"
