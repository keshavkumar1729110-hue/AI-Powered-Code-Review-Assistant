"""Curated Python defect/security benchmark evaluating recall and false-positive rate."""

from pathlib import Path

from ai.agents.pipeline import run_multi_agent_pipeline
from engines.bug_detection.ruff_runner import run_ruff_analysis
from engines.code_parser.dependency_graph import build_dependency_graph
from engines.code_parser.python_ast import parse_python_project
from engines.code_parser.treesitter_parser import parse_with_treesitter
from engines.performance.static_perf import run_static_performance_analysis
from engines.security_analysis.bandit_runner import run_bandit_analysis
from engines.security_analysis.secret_scanner import scan_for_secrets


def _run_benchmark_project(root: Path):
    parsed, ast_sigs = parse_python_project(root)
    ts = parse_with_treesitter(root)
    graph = build_dependency_graph(parsed)
    signals = (
        ast_sigs
        + run_ruff_analysis(root)
        + run_bandit_analysis(root)
        + scan_for_secrets(root)
        + run_static_performance_analysis(root)
    )
    return run_multi_agent_pipeline(
        project_root=root,
        parsed_files=parsed,
        ts_analyses=ts,
        dep_graph=graph,
        raw_signals=signals,
    )


def test_benchmark_seeded_defects_high_recall(tmp_path: Path) -> None:
    fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "pkg" / "mod_a.py").write_text(
        f'AWS_ACCESS_KEY = "{fake_aws}"\n'
        "import subprocess\n"
        "import time\n"
        "import pkg.mod_b\n\n"
        "async def run_task(user_cmd, cache=[]):\n"
        "    time.sleep(0.2)\n"
        "    try:\n"
        "        return subprocess.run(user_cmd, shell=True)\n"
        "    except:\n"
        "        return None\n",
        encoding="utf-8",
    )
    (tmp_path / "pkg" / "mod_b.py").write_text(
        "import pkg.mod_a\n\n"
        "def parse_expr(raw):\n"
        "    return eval(raw)\n",
        encoding="utf-8",
    )
    (tmp_path / "pkg" / "syntax_err.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    out = _run_benchmark_project(tmp_path)
    categories = {f.category for f in out.verified_findings}
    assert {
        "secret_exposure",
        "security",
        "performance",
        "bug_risk",
        "error_handling",
        "architecture",
        "syntax_error",
    }.issubset(categories)
    assert out.quality_score < 60.0


def test_benchmark_clean_reference_project_zero_false_positives(tmp_path: Path) -> None:
    (tmp_path / "math_utils.py").write_text(
        '"""Pure arithmetic utilities."""\n\n'
        "def add_numbers(left: int, right: int) -> int:\n"
        '    """Return the sum of two integers."""\n'
        "    return left + right\n\n"
        "def clamp(value: float, low: float, high: float) -> float:\n"
        '    """Clamp value into [low, high]."""\n'
        "    if low > high:\n"
        "        raise ValueError('low must not exceed high')\n"
        "    return max(low, min(value, high))\n",
        encoding="utf-8",
    )
    (tmp_path / "test_math_utils.py").write_text(
        "from math_utils import add_numbers, clamp\n\n"
        "def test_add_and_clamp() -> None:\n"
        "    assert add_numbers(2, 3) == 5\n"
        "    assert clamp(15.0, 0.0, 10.0) == 10.0\n",
        encoding="utf-8",
    )

    out = _run_benchmark_project(tmp_path)
    assert out.verified_findings == []
    assert out.quality_score == 100.0
