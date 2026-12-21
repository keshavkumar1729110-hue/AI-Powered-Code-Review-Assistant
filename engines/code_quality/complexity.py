"""AST-based cyclomatic complexity and maintainability analyzer."""

import ast
from pathlib import Path

from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.signals import RawSignal, extract_code_snippet, iter_python_files

_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.With,
    ast.AsyncWith,
    ast.IfExp,
)


def _cyclomatic_complexity(fn_node: ast.AST) -> int:
    complexity = 1
    for child in ast.walk(fn_node):
        if isinstance(child, _BRANCH_NODES):
            complexity += 1
        elif isinstance(child, ast.BoolOp):
            complexity += max(0, len(child.values) - 1)
    return complexity


def run_code_quality_analysis(
    project_root: Path,
    *,
    complexity_threshold: int = 10,
) -> tuple[list[RawSignal], dict[str, float]]:
    """Compute per-function cyclomatic complexity and emit signals above threshold."""
    signals: list[RawSignal] = []
    complexities: list[int] = []

    for py_file in iter_python_files(project_root):
        rel_path = py_file.relative_to(project_root).as_posix()
        source = py_file.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(source, filename=rel_path)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                cc = _cyclomatic_complexity(node)
                complexities.append(cc)
                if cc >= complexity_threshold:
                    end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
                    sev = Severity.MEDIUM if cc >= 15 else Severity.LOW
                    signals.append(
                        RawSignal(
                            engine_name="code_quality",
                            rule_id="QUAL-HIGH-COMPLEXITY",
                            category="code_quality",
                            title=f"High cyclomatic complexity ({cc}) in '{node.name}'",
                            severity=sev,
                            confidence=0.92,
                            file_path=rel_path,
                            start_line=node.lineno,
                            end_line=end_line,
                            description=(
                                f"Function '{node.name}' has cyclomatic complexity {cc} "
                                f"(threshold: {complexity_threshold}), indicating dense branching."
                            ),
                            impact="Increases cognitive load and makes unit-test branch coverage harder.",
                            evidence_source=EvidenceSourceType.AST,
                            evidence_summary=f"AST branch count yields McCabe complexity={cc} for '{node.name}'.",
                            code_snippet=extract_code_snippet(py_file, node.lineno, node.lineno),
                            verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                            metadata={"cyclomatic_complexity": cc, "function": node.name},
                        )
                    )

    metrics = {
        "functions_analyzed": float(len(complexities)),
        "avg_complexity": round(sum(complexities) / len(complexities), 2) if complexities else 0.0,
        "max_complexity": float(max(complexities)) if complexities else 0.0,
    }
    return signals, metrics
