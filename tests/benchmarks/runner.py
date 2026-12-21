"""Reproducible staging benchmark harness for Sentinel AI (Task 7).

Executes the real Sentinel AI orchestrator (`execute_python_review`), static/AST engines,
multi-agent pipeline, fix generator, and isolated sandbox verifier against the controlled
synthetic dataset in `tests/benchmarks/dataset.py`.

Never modifies production data, never uses real credentials, and never fabricates results.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tracemalloc
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from ai.agents.pipeline import run_multi_agent_pipeline
from ai.cache import AnalysisCache
from ai.model_router.provider import ModelRouter
from backend.core.config import get_settings
from backend.db.models import (
    Evidence,
    Finding,
    Organization,
    RepoProvider,
    Repository,
    Review,
    ReviewSourceType,
    ReviewStatus,
    SuggestedFix,
)
from engines.bug_detection.ruff_runner import run_ruff_analysis
from engines.code_parser.dependency_graph import build_dependency_graph
from engines.code_parser.python_ast import parse_python_project
from engines.code_parser.treesitter_parser import parse_with_treesitter
from engines.code_quality.complexity import run_code_quality_analysis
from engines.performance.static_perf import run_static_performance_analysis
from engines.security_analysis.bandit_runner import run_bandit_analysis
from engines.security_analysis.secret_scanner import scan_for_secrets
from engines.security_analysis.semgrep_runner import run_semgrep_analysis
from engines.testing.patch_applier import PatchApplyError, apply_patch_in_directory
from engines.verification.sandbox_runner import verify_patch_in_sandbox
from tests.benchmarks.dataset import BenchmarkCase, ExpectedFinding, build_benchmark_corpus


def _get_process_rss_mb() -> float:
    """Best-effort cross-platform process RSS measurement in MiB."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.K32GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            handle = k32.GetCurrentProcess()
            if k32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return round(counters.WorkingSetSize / (1024 * 1024), 2)
        except (OSError, AttributeError):
            return 0.0
    return 0.0


def _compatible_category(expected_cat: str, actual_cat: str) -> bool:
    if expected_cat == actual_cat:
        return True
    bug_family = {"bug_risk", "logic_error", "error_handling", "syntax_error"}
    if expected_cat in bug_family and actual_cat in bug_family:
        return True
    sec_family = {"security", "secret_exposure"}
    if expected_cat in sec_family and actual_cat in sec_family:
        return True
    qual_family = {"code_quality", "style_or_lint", "architecture"}
    return expected_cat in qual_family and actual_cat in qual_family


def _finding_matches(
    exp: ExpectedFinding,
    actual: dict[str, Any],
    *,
    line_tolerance: int = 2,
) -> bool:
    if actual["file_path"] != exp.file_path:
        return False

    a_start = int(actual["start_line"])
    a_end = int(actual["end_line"])
    e_start, e_end = exp.line_range
    lines_overlap = (a_start <= e_end + line_tolerance) and (a_end >= e_start - line_tolerance)
    if not lines_overlap:
        return False

    rule_ids = set(actual.get("rule_ids") or [])
    if exp.rule_hints and rule_ids.intersection(exp.rule_hints):
        return True

    return _compatible_category(exp.category, actual["category"])


@dataclass
class FixEvaluationResult:
    case_id: str
    finding_code: str
    finding_title: str
    fix_generated: bool
    patch_applies_cleanly: bool
    sentinel_repro_failed_before: bool | None
    sentinel_verify_passed: bool | None
    functional_before_passed: bool | None
    functional_after_passed: bool | None
    functional_preserved: bool | None
    security_improved: bool | None
    introduced_new_findings: list[str] = field(default_factory=list)
    notes: str = ""


@dataclass
class CaseBenchmarkResult:
    case_id: str
    suite: str
    language: str
    provenance_origin: str
    expected_ai_origin: str | None
    expected_count: int
    actual_count: int
    tp: int
    fp: int
    fn: int
    severity_matches: int
    severity_total: int
    detection_status: str  # PASS | PARTIAL | FAIL | TN_PASS | TN_FAIL | UNSUPPORTED
    latency_ms: int
    quality_score: float
    token_usage: dict[str, Any]
    expected_summary: list[dict[str, Any]]
    actual_findings: list[dict[str, Any]]
    false_positives: list[dict[str, Any]]
    false_negatives: list[dict[str, Any]]
    fix_evaluations: list[FixEvaluationResult] = field(default_factory=list)
    ai_detection_output: dict[str, Any] = field(default_factory=dict)


@dataclass
class ScaleBenchmarkResult:
    name: str
    file_count: int
    total_lines: int
    seeded_defects: int
    detected_defects: int
    total_findings: int
    parse_ms: float
    scan_ms: float
    pipeline_ms: float
    total_ms: float
    peak_tracemalloc_mb: float
    rss_mb: float
    cache_hit_ms: float | None = None
    notes: str = ""


def _materialize_case(case: BenchmarkCase, target_dir: Path) -> None:
    for rel_path, content in case.files.items():
        full_path = target_dir / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(content, encoding="utf-8")


def _run_pytest_snippet(work_dir: Path, test_code: str) -> tuple[bool, str]:
    tests_dir = work_dir / "_bench_tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    test_file = tests_dir / "test_functional_oracle.py"
    test_file.write_text(test_code, encoding="utf-8")

    env = dict(os.environ)
    env["PYTHONPATH"] = str(work_dir.resolve())
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(test_file)],
        cwd=str(work_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    return proc.returncode == 0, (proc.stdout + "\n" + proc.stderr).strip()[-600:]


def _evaluate_fixes_for_case(
    *,
    case: BenchmarkCase,
    project_dir: Path,
    db_findings: list[Finding],
    db_fixes: list[SuggestedFix],
) -> list[FixEvaluationResult]:
    results: list[FixEvaluationResult] = []
    fix_by_finding = {fx.finding_id: fx for fx in db_fixes}

    for finding in db_findings:
        fix = fix_by_finding.get(finding.id)
        if fix is None:
            continue

        # 1. Sentinel's own sandbox verification
        repro_res, patch_res = verify_patch_in_sandbox(
            source_snapshot=project_dir,
            diff_patch=fix.diff_patch,
            generated_test_code=fix.generated_test_code,
            run_regression_suite=False,
        )
        sentinel_repro_failed = (repro_res.exit_code != 0) if repro_res is not None else None
        sentinel_verify_passed = (
            patch_res.exit_code == 0 and patch_res.passed_count >= 1 and patch_res.failed_count == 0
        )

        # 2. Independent patch application + functional oracle + post-patch security re-scan
        patch_applies = False
        func_before: bool | None = None
        func_after: bool | None = None
        func_preserved: bool | None = None
        sec_improved: bool | None = None
        new_finding_titles: list[str] = []
        notes: list[str] = []

        if case.functional_test_code:
            with tempfile.TemporaryDirectory(prefix="bench_before_") as before_dir_str:
                before_dir = Path(before_dir_str) / "project"
                shutil.copytree(project_dir, before_dir)
                func_before, before_out = _run_pytest_snippet(before_dir, case.functional_test_code)
                if not func_before:
                    notes.append(f"before_test_failed: {before_out[:160]}")

        with tempfile.TemporaryDirectory(prefix="bench_after_") as after_dir_str:
            after_dir = Path(after_dir_str) / "project"
            shutil.copytree(project_dir, after_dir)
            try:
                apply_patch_in_directory(after_dir, fix.diff_patch)
                patch_applies = True
            except PatchApplyError as exc:
                notes.append(f"patch_apply_error: {exc}")

            if patch_applies:
                # Re-scan patched project deterministically to check security improvement & regressions
                before_signals = (
                    parse_python_project(project_dir)[1]
                    + run_ruff_analysis(project_dir)
                    + run_bandit_analysis(project_dir)
                    + scan_for_secrets(project_dir)
                    + run_static_performance_analysis(project_dir)
                )
                after_signals = (
                    parse_python_project(after_dir)[1]
                    + run_ruff_analysis(after_dir)
                    + run_bandit_analysis(after_dir)
                    + scan_for_secrets(after_dir)
                    + run_static_performance_analysis(after_dir)
                )

                before_keys = {(s.rule_id, s.file_path) for s in before_signals}
                after_keys = {(s.rule_id, s.file_path) for s in after_signals}
                added_keys = after_keys - before_keys
                new_finding_titles = [
                    f"{s.rule_id} ({s.file_path}:{s.start_line})"
                    for s in after_signals
                    if (s.rule_id, s.file_path) in added_keys
                ]
                sec_improved = len(after_signals) < len(before_signals)

                if case.functional_test_code:
                    func_after, after_out = _run_pytest_snippet(after_dir, case.functional_test_code)
                    if not func_after:
                        notes.append(f"after_test_failed: {after_out[:160]}")
                    # Original functionality preserved if after_test passes (note: TC-001/002/012/013 test fixed behavior too)
                    func_preserved = bool(func_after)

        results.append(
            FixEvaluationResult(
                case_id=case.case_id,
                finding_code=finding.code,
                finding_title=finding.title,
                fix_generated=True,
                patch_applies_cleanly=patch_applies,
                sentinel_repro_failed_before=sentinel_repro_failed,
                sentinel_verify_passed=sentinel_verify_passed,
                functional_before_passed=func_before,
                functional_after_passed=func_after,
                functional_preserved=func_preserved,
                security_improved=sec_improved,
                introduced_new_findings=new_finding_titles,
                notes="; ".join(notes),
            )
        )

    return results


def _run_scale_benchmarks() -> list[ScaleBenchmarkResult]:
    results: list[ScaleBenchmarkResult] = []

    # 1. Cold vs Cache-Hit Benchmark
    with tempfile.TemporaryDirectory(prefix="bench_cache_") as tmp:
        proj = Path(tmp) / "proj"
        proj.mkdir()
        case14 = next(c for c in build_benchmark_corpus() if c.case_id == "TC-014")
        _materialize_case(case14, proj)
        cache = AnalysisCache()

        t0 = time.perf_counter()
        parsed, ast_sigs = parse_python_project(proj)
        ts = parse_with_treesitter(proj)
        graph = build_dependency_graph(parsed)
        t_parse = (time.perf_counter() - t0) * 1000

        t1 = time.perf_counter()
        sigs = (
            ast_sigs
            + run_ruff_analysis(proj)
            + run_bandit_analysis(proj)
            + run_semgrep_analysis(proj)
            + scan_for_secrets(proj)
            + run_static_performance_analysis(proj)
            + run_code_quality_analysis(proj)[0]
        )
        t_scan = (time.perf_counter() - t1) * 1000

        t2 = time.perf_counter()
        out_cold = run_multi_agent_pipeline(
            project_root=proj,
            parsed_files=parsed,
            ts_analyses=ts,
            dep_graph=graph,
            raw_signals=sigs,
            cache=cache,
        )
        t_pipe_cold = (time.perf_counter() - t2) * 1000

        t3 = time.perf_counter()
        out_hit = run_multi_agent_pipeline(
            project_root=proj,
            parsed_files=parsed,
            ts_analyses=ts,
            dep_graph=graph,
            raw_signals=sigs,
            cache=cache,
        )
        t_pipe_hit = (time.perf_counter() - t3) * 1000
        assert out_hit.token_usage.get("cache_hit") is True

        results.append(
            ScaleBenchmarkResult(
                name="PERF-CACHE-TC014",
                file_count=len(parsed),
                total_lines=sum(p.line_count for p in parsed),
                seeded_defects=4,
                detected_defects=len(out_cold.verified_findings),
                total_findings=len(out_cold.verified_findings),
                parse_ms=round(t_parse, 2),
                scan_ms=round(t_scan, 2),
                pipeline_ms=round(t_pipe_cold, 2),
                total_ms=round(t_parse + t_scan + t_pipe_cold, 2),
                peak_tracemalloc_mb=0.0,
                rss_mb=_get_process_rss_mb(),
                cache_hit_ms=round(t_pipe_hit, 4),
                notes="Cold pipeline vs in-memory AnalysisCache hit on TC-014.",
            )
        )

    # 2. Large File Benchmarks (2,500 lines and 10,000 lines)
    for label, fn_count, seeded in (("PERF-LARGE-2500L", 125, 5), ("PERF-LARGE-10000L", 500, 10)):
        with tempfile.TemporaryDirectory(prefix=f"{label}_") as tmp:
            proj = Path(tmp)
            lines = ['"""Synthetic large module for scale testing."""\n']
            for idx in range(fn_count):
                if idx < seeded:
                    # Seed alternating defects: mutable default & bare except
                    if idx % 2 == 0:
                        lines.append(
                            f"def fn_{idx}(x, cache=[]):\n"
                            f"    cache.append(x)\n"
                            f"    return len(cache)\n\n"
                        )
                    else:
                        lines.append(
                            f"def fn_{idx}(x):\n"
                            f"    try:\n"
                            f"        return int(x)\n"
                            f"    except:\n"
                            f"        return 0\n\n"
                        )
                else:
                    lines.extend(
                        [
                            f"def fn_{idx}(val: int) -> int:\n",
                            f'    """Compute deterministic transform #{idx}."""\n',
                            "    acc = val\n",
                            "    for step in range(3):\n",
                            "        acc += step\n",
                            "    if acc > 100:\n",
                            "        return acc - 1\n",
                            "    elif acc > 50:\n",
                            "        return acc + 1\n",
                            "    elif acc > 25:\n",
                            "        return acc + 2\n",
                            "    elif acc > 10:\n",
                            "        return acc + 3\n",
                            "    elif acc > 5:\n",
                            "        return acc + 4\n",
                            "    elif acc > 1:\n",
                            "        return acc + 5\n",
                            "    else:\n",
                            "        return acc\n\n",
                        ]
                    )
            big_file = proj / "large_module.py"
            big_file.write_text("".join(lines), encoding="utf-8")

            tracemalloc.start()
            t0 = time.perf_counter()
            parsed, ast_sigs = parse_python_project(proj)
            ts = parse_with_treesitter(proj)
            graph = build_dependency_graph(parsed)
            t_parse = (time.perf_counter() - t0) * 1000

            t1 = time.perf_counter()
            sigs = (
                ast_sigs
                + run_ruff_analysis(proj)
                + run_bandit_analysis(proj)
                + scan_for_secrets(proj)
                + run_static_performance_analysis(proj)
                + run_code_quality_analysis(proj)[0]
            )
            t_scan = (time.perf_counter() - t1) * 1000

            t2 = time.perf_counter()
            out = run_multi_agent_pipeline(
                project_root=proj,
                parsed_files=parsed,
                ts_analyses=ts,
                dep_graph=graph,
                raw_signals=sigs,
                cache=AnalysisCache(),
            )
            t_pipe = (time.perf_counter() - t2) * 1000
            _curr, peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            results.append(
                ScaleBenchmarkResult(
                    name=label,
                    file_count=len(parsed),
                    total_lines=sum(p.line_count for p in parsed),
                    seeded_defects=seeded,
                    detected_defects=len(out.verified_findings),
                    total_findings=len(out.verified_findings),
                    parse_ms=round(t_parse, 2),
                    scan_ms=round(t_scan, 2),
                    pipeline_ms=round(t_pipe, 2),
                    total_ms=round(t_parse + t_scan + t_pipe, 2),
                    peak_tracemalloc_mb=round(peak_bytes / (1024 * 1024), 2),
                    rss_mb=_get_process_rss_mb(),
                    notes="Single large Python file scale test.",
                )
            )

    # 3. Multi-File Repository Benchmark (30 modules, 2 circular dependencies, 10 defects across files #1-#30)
    with tempfile.TemporaryDirectory(prefix="PERF-REPO-30_") as tmp:
        proj = Path(tmp) / "pkg"
        proj.mkdir()
        (proj / "__init__.py").write_text("", encoding="utf-8")
        for i in range(1, 31):
            body = [f'"""Module {i}."""\n']
            if i == 1:
                body.append("import pkg.mod_02\n")
            elif i == 2:
                body.append("import pkg.mod_01\n")
            elif i == 25:
                body.append("import pkg.mod_26\n")
            elif i == 26:
                body.append("import pkg.mod_25\n")

            if i % 3 == 0:  # 10 seeded defects across modules 3,6,9,...,30
                body.append(
                    f"def worker_{i}(val, items=[]):\n"
                    "    items.append(val)\n"
                    "    return items\n"
                )
            else:
                body.append(
                    f"def helper_{i}(val: int) -> int:\n"
                    "    return val + 1\n"
                )
            (proj / f"mod_{i:02d}.py").write_text("".join(body), encoding="utf-8")

        tracemalloc.start()
        t0 = time.perf_counter()
        parsed, ast_sigs = parse_python_project(Path(tmp))
        ts = parse_with_treesitter(Path(tmp))
        graph = build_dependency_graph(parsed)
        t_parse = (time.perf_counter() - t0) * 1000

        t1 = time.perf_counter()
        sigs = (
            ast_sigs
            + run_ruff_analysis(Path(tmp))
            + run_bandit_analysis(Path(tmp))
            + scan_for_secrets(Path(tmp))
            + run_static_performance_analysis(Path(tmp))
            + run_code_quality_analysis(Path(tmp))[0]
        )
        t_scan = (time.perf_counter() - t1) * 1000

        t2 = time.perf_counter()
        out = run_multi_agent_pipeline(
            project_root=Path(tmp),
            parsed_files=parsed,
            ts_analyses=ts,
            dep_graph=graph,
            raw_signals=sigs,
            cache=AnalysisCache(),
        )
        t_pipe = (time.perf_counter() - t2) * 1000
        _curr, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        results.append(
            ScaleBenchmarkResult(
                name="PERF-REPO-30",
                file_count=len(parsed),
                total_lines=sum(p.line_count for p in parsed),
                seeded_defects=12,  # 10 mutable defaults + 2 circular import cycles
                detected_defects=len(out.verified_findings),
                total_findings=len(out.verified_findings),
                parse_ms=round(t_parse, 2),
                scan_ms=round(t_scan, 2),
                pipeline_ms=round(t_pipe, 2),
                total_ms=round(t_parse + t_scan + t_pipe, 2),
                peak_tracemalloc_mb=round(peak_bytes / (1024 * 1024), 2),
                rss_mb=_get_process_rss_mb(),
                notes=(
                    f"31 Python files (30 modules + __init__.py), {len(graph.edges)} import edges, "
                    f"{len(graph.circular_dependencies)} cycles detected. "
                    "Coordinator caps LLM prioritized_files at 20 while deterministic scanners cover all 31."
                ),
            )
        )

    return results


def run_full_benchmark(output_json_path: Path | None = None) -> dict[str, Any]:
    """Run the complete Task 7 benchmark suite inside an isolated staging configuration."""
    corpus = build_benchmark_corpus()

    with tempfile.TemporaryDirectory(prefix="sentinel_bench_staging_") as staging_root_str:
        staging_root = Path(staging_root_str)
        db_file = staging_root / "staging_benchmark.db"
        db_url = f"sqlite:///{db_file.as_posix()}"

        # Isolate environment variables for staging-only execution without touching .env or prod
        prev_env = {k: os.environ.get(k) for k in ("DATABASE_URL", "ENVIRONMENT", "DEBUG", "JWT_SECRET_KEY", "STORAGE_ROOT")}
        os.environ["DATABASE_URL"] = db_url
        os.environ["ENVIRONMENT"] = "staging"
        os.environ["DEBUG"] = "false"
        os.environ["JWT_SECRET_KEY"] = "staging-benchmark-ephemeral-key-32-chars-minimum-ok"
        os.environ["STORAGE_ROOT"] = str(staging_root / "storage")
        get_settings.cache_clear()

        try:
            alembic_cfg = Config("alembic.ini")
            alembic_cfg.set_main_option("sqlalchemy.url", db_url)
            command.upgrade(alembic_cfg, "head")

            engine = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
            SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

            # Import orchestrator AFTER staging settings are configured
            from backend.reviews import orchestrator as orch

            # Ensure fresh in-memory cache for clean cold measurements
            orch._ANALYSIS_CACHE = AnalysisCache()

            case_results: list[CaseBenchmarkResult] = []
            with SessionLocal() as db:
                org = Organization(name="Benchmark Staging Org", slug="bench-staging-org")
                db.add(org)
                db.flush()

                for case in corpus:
                    repo = Repository(
                        organization_id=org.id,
                        provider=RepoProvider.UPLOAD,
                        full_name=f"bench/{case.case_id.lower()}",
                        default_branch="main",
                        primary_language=case.language,
                        is_active=True,
                    )
                    db.add(repo)
                    db.flush()

                    review = Review(
                        organization_id=org.id,
                        repository_id=repo.id,
                        source_type=ReviewSourceType.UPLOAD,
                        status=ReviewStatus.QUEUED,
                    )
                    db.add(review)
                    db.commit()
                    db.refresh(review)

                    case_dir = staging_root / "snapshots" / case.case_id
                    case_dir.mkdir(parents=True, exist_ok=True)
                    _materialize_case(case, case_dir)

                    completed_review = orch.execute_python_review(review.id, case_dir, db)

                    db_findings = (
                        db.execute(
                            select(Finding)
                            .where(Finding.review_id == completed_review.id)
                            .order_by(Finding.code.asc())
                        )
                        .scalars()
                        .all()
                    )
                    db_fixes = (
                        db.execute(
                            select(SuggestedFix)
                            .join(Finding, SuggestedFix.finding_id == Finding.id)
                            .where(Finding.review_id == completed_review.id)
                        )
                        .scalars()
                        .all()
                    )

                    actual_serialized: list[dict[str, Any]] = []
                    for f in db_findings:
                        ev_rows = (
                            db.execute(select(Evidence).where(Evidence.finding_id == f.id))
                            .scalars()
                            .all()
                        )
                        rule_ids = [
                            str((ev.metadata_json or {}).get("rule_id") or "")
                            for ev in ev_rows
                            if (ev.metadata_json or {}).get("rule_id")
                        ]
                        actual_serialized.append(
                            {
                                "code": f.code,
                                "engine": f.engine_name,
                                "category": f.category,
                                "title": f.title,
                                "severity": f.severity.value,
                                "confidence": f.confidence,
                                "file_path": f.file_path,
                                "start_line": f.start_line,
                                "end_line": f.end_line,
                                "cwe_id": f.cwe_id,
                                "rule_ids": rule_ids,
                                "verification_status": f.verification_status.value,
                            }
                        )

                    # Greedy 1-to-1 matching against expected findings
                    matched_actual_indices: set[int] = set()
                    tp = 0
                    fn = 0
                    sev_matches = 0
                    fn_examples: list[dict[str, Any]] = []

                    for exp in case.expected_findings:
                        matched_idx: int | None = None
                        for idx, act in enumerate(actual_serialized):
                            if idx in matched_actual_indices:
                                continue
                            if _finding_matches(exp, act):
                                matched_idx = idx
                                break
                        if matched_idx is not None:
                            matched_actual_indices.add(matched_idx)
                            tp += 1
                            if actual_serialized[matched_idx]["severity"] == exp.severity:
                                sev_matches += 1
                        else:
                            fn += 1
                            fn_examples.append(
                                {
                                    "case_id": case.case_id,
                                    "file_path": exp.file_path,
                                    "line_range": list(exp.line_range),
                                    "category": exp.category,
                                    "severity": exp.severity,
                                    "description": exp.description,
                                }
                            )

                    fp_examples = [
                        {"case_id": case.case_id, **act}
                        for idx, act in enumerate(actual_serialized)
                        if idx not in matched_actual_indices
                    ]
                    fp = len(fp_examples)

                    if case.language != "python":
                        status_label = "UNSUPPORTED"
                    elif not case.expected_findings:
                        status_label = "TN_PASS" if fp == 0 else "TN_FAIL"
                    elif tp == len(case.expected_findings) and fp == 0:
                        status_label = "PASS"
                    elif tp > 0:
                        status_label = "PARTIAL"
                    else:
                        status_label = "FAIL"

                    fix_evals = _evaluate_fixes_for_case(
                        case=case,
                        project_dir=case_dir,
                        db_findings=db_findings,
                        db_fixes=db_fixes,
                    )

                    ai_detection_out = {}
                    if case.expected_ai_origin is not None:
                        ai_detection_out = {
                            "implemented": False,
                            "predicted_origin": None,
                            "confidence": None,
                            "defect_findings_count": len(actual_serialized),
                            "note": "Engine 04 (AI-Code Pattern Analysis) is not implemented in codebase.",
                        }

                    case_results.append(
                        CaseBenchmarkResult(
                            case_id=case.case_id,
                            suite=case.suite,
                            language=case.language,
                            provenance_origin=case.provenance_origin,
                            expected_ai_origin=case.expected_ai_origin,
                            expected_count=len(case.expected_findings),
                            actual_count=len(actual_serialized),
                            tp=tp,
                            fp=fp,
                            fn=fn,
                            severity_matches=sev_matches,
                            severity_total=tp,
                            detection_status=status_label,
                            latency_ms=int(completed_review.latency_ms or 0),
                            quality_score=float(completed_review.quality_score or 100.0),
                            token_usage=completed_review.token_usage or {},
                            expected_summary=[asdict(e) for e in case.expected_findings],
                            actual_findings=actual_serialized,
                            false_positives=fp_examples,
                            false_negatives=fn_examples,
                            fix_evaluations=fix_evals,
                            ai_detection_output=ai_detection_out,
                        )
                    )

            engine.dispose()
        finally:
            for k, val in prev_env.items():
                if val is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = val
            get_settings.cache_clear()

    # Aggregate Phase 6 Metrics
    total_tp = sum(r.tp for r in case_results)
    total_fp = sum(r.fp for r in case_results)
    total_fn = sum(r.fn for r in case_results)

    # Python-only subset metrics (excluding unsupported language probe TC-033)
    py_results = [r for r in case_results if r.language == "python"]
    py_tp = sum(r.tp for r in py_results)
    py_fp = sum(r.fp for r in py_results)
    py_fn = sum(r.fn for r in py_results)

    def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        fnr = fn / (tp + fn) if (tp + fn) > 0 else 0.0
        return {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "fnr": round(fnr, 4),
        }

    # Negative controls (clean samples) FPR
    neg_controls = [r for r in py_results if r.expected_count == 0]
    neg_controls_clean = sum(1 for r in neg_controls if r.fp == 0)
    neg_control_fpr = round(
        sum(1 for r in neg_controls if r.fp > 0) / len(neg_controls), 4
    ) if neg_controls else 0.0

    # Per-suite breakdown
    suite_names = sorted({r.suite for r in case_results})
    suite_metrics: dict[str, Any] = {}
    for sname in suite_names:
        sub = [r for r in case_results if r.suite == sname]
        s_tp = sum(r.tp for r in sub)
        s_fp = sum(r.fp for r in sub)
        s_fn = sum(r.fn for r in sub)
        s_sev_m = sum(r.severity_matches for r in sub)
        s_sev_t = sum(r.severity_total for r in sub)
        suite_metrics[sname] = {
            **_prf(s_tp, s_fp, s_fn),
            "cases": len(sub),
            "severity_accuracy": round(s_sev_m / s_sev_t, 4) if s_sev_t > 0 else None,
        }

    # Case-level detection accuracy (exact PASS or TN_PASS out of all cases)
    exact_pass_cases = sum(1 for r in case_results if r.detection_status in {"PASS", "TN_PASS"})
    partial_or_pass_cases = sum(
        1 for r in case_results if r.detection_status in {"PASS", "TN_PASS", "PARTIAL"}
    )
    sev_matched = sum(r.severity_matches for r in case_results)
    sev_total = sum(r.severity_total for r in case_results)

    # Fix evaluation metrics
    all_fixes = [fe for r in case_results for fe in r.fix_evaluations]
    fixable_expected_total = sum(
        1 for c in corpus for e in c.expected_findings if e.fixable_expected
    )
    fixes_verified_ok = sum(1 for fe in all_fixes if fe.sentinel_verify_passed)
    fixes_func_preserved = sum(1 for fe in all_fixes if fe.functional_preserved is True)
    fixes_func_tested = sum(1 for fe in all_fixes if fe.functional_preserved is not None)
    fixes_sec_improved = sum(1 for fe in all_fixes if fe.security_improved is True)
    fixes_no_new_bugs = sum(1 for fe in all_fixes if fe.patch_applies_cleanly and not fe.introduced_new_findings)

    # Scale benchmarks
    scale_results = _run_scale_benchmarks()

    # Engine / Environment diagnostics
    router = ModelRouter()
    latencies = sorted(r.latency_ms for r in case_results)
    p50_ms = latencies[len(latencies) // 2] if latencies else 0
    p95_idx = min(len(latencies) - 1, int(len(latencies) * 0.95)) if latencies else 0
    p95_ms = latencies[p95_idx] if latencies else 0

    report = {
        "environment": {
            "staging_mode": "isolated_staging_sqlite_db",
            "llm_provider_configured": router.provider.provider_name,
            "llm_active": router.is_llm_active,
            "llm_fast_model": router.fast_model,
            "llm_reasoning_model": router.reasoning_model,
            "semgrep_cli_installed": shutil.which("semgrep") is not None,
            "pip_audit_engine_implemented": False,
            "duplicate_code_engine_implemented": False,
            "ai_detection_engine_implemented": False,
            "supported_languages": ["python"],
        },
        "summary_metrics": {
            "overall_including_all_suites": _prf(total_tp, total_fp, total_fn),
            "python_only": _prf(py_tp, py_fp, py_fn),
            "finding_fpr_of_reported": round(total_fp / (total_tp + total_fp), 4)
            if (total_tp + total_fp) > 0
            else 0.0,
            "clean_control_case_fpr": neg_control_fpr,
            "clean_controls_passed": f"{neg_controls_clean}/{len(neg_controls)}",
            "case_exact_detection_accuracy": round(exact_pass_cases / len(case_results), 4),
            "case_partial_or_exact_accuracy": round(partial_or_pass_cases / len(case_results), 4),
            "severity_classification_accuracy": round(sev_matched / sev_total, 4)
            if sev_total > 0
            else 0.0,
            "severity_matches": f"{sev_matched}/{sev_total}",
            "fix_metrics": {
                "fixable_expected_findings": fixable_expected_total,
                "fixes_generated": len(all_fixes),
                "sentinel_sandbox_verified": fixes_verified_ok,
                "functional_preserved": f"{fixes_func_preserved}/{fixes_func_tested}",
                "security_improved": f"{fixes_sec_improved}/{len(all_fixes)}",
                "no_new_static_regressions": f"{fixes_no_new_bugs}/{len(all_fixes)}",
                "effective_fix_acceptance_rate": round(
                    fixes_func_preserved / len(all_fixes), 4
                )
                if all_fixes
                else 0.0,
            },
            "performance": {
                "case_latency_min_ms": min(latencies) if latencies else 0,
                "case_latency_p50_ms": p50_ms,
                "case_latency_p95_ms": p95_ms,
                "case_latency_max_ms": max(latencies) if latencies else 0,
                "total_llm_calls": sum(int((r.token_usage or {}).get("calls") or 0) for r in case_results),
                "total_tokens_consumed": sum(
                    int((r.token_usage or {}).get("total_tokens") or 0) for r in case_results
                ),
            },
        },
        "suite_metrics": suite_metrics,
        "cases": [asdict(r) for r in case_results],
        "scale_benchmarks": [asdict(s) for s in scale_results],
    }

    if output_json_path is not None:
        output_json_path.parent.mkdir(parents=True, exist_ok=True)
        output_json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


if __name__ == "__main__":
    out_path = Path(__file__).resolve().parent / "latest_benchmark_results.json"
    summary = run_full_benchmark(output_json_path=out_path)
    print(json.dumps(summary["summary_metrics"], indent=2))
    print(json.dumps(summary["suite_metrics"], indent=2))
