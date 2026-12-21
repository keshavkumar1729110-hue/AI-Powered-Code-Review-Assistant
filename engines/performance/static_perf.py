"""AST-based static performance estimator (nested loops, N+1 queries, blocking async calls)."""

import ast
from pathlib import Path

from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.signals import RawSignal, extract_code_snippet, iter_python_files

_BLOCKING_CALLS_IN_ASYNC = {
    "time.sleep",
    "requests.get",
    "requests.post",
    "requests.put",
    "requests.delete",
    "urllib.request.urlopen",
    "subprocess.run",
    "subprocess.Popen",
}

_QUERY_METHOD_NAMES = {"execute", "query", "get", "filter", "fetchall", "fetchone", "scalar"}


def _call_dotted_name(node: ast.Call) -> str:
    parts: list[str] = []
    cur: ast.AST = node.func
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    return ".".join(reversed(parts))


class _PerfVisitor(ast.NodeVisitor):
    def __init__(self, file_path: Path, rel_path: str) -> None:
        self.file_path = file_path
        self.rel_path = rel_path
        self.loop_depth = 0
        self.in_async = False
        self.signals: list[RawSignal] = []

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        prev = self.in_async
        self.in_async = True
        self.generic_visit(node)
        self.in_async = prev

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        prev = self.in_async
        self.in_async = False
        self.generic_visit(node)
        self.in_async = prev

    def _visit_loop(self, node: ast.For | ast.AsyncFor | ast.While) -> None:
        self.loop_depth += 1
        if self.loop_depth == 2:
            end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
            self.signals.append(
                RawSignal(
                    engine_name="performance_static",
                    rule_id="PERF-NESTED-LOOP",
                    category="performance",
                    title="Nested loop indicates potential O(n^2) static complexity",
                    severity=Severity.LOW,
                    confidence=0.78,
                    file_path=self.rel_path,
                    start_line=node.lineno,
                    end_line=end_line,
                    description=(
                        "Static AST estimate: nested iteration detected. Depending on input cardinality, "
                        "this loop may exhibit quadratic O(n^2) growth."
                    ),
                    impact="Latency may degrade super-linearly on larger collections (static estimate).",
                    evidence_source=EvidenceSourceType.AST,
                    evidence_summary=f"Nested loop at depth {self.loop_depth} starting at line {node.lineno}.",
                    code_snippet=extract_code_snippet(self.file_path, node.lineno, node.lineno),
                    verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                    metadata={"static_estimate": True, "loop_depth": self.loop_depth},
                )
            )
        self.generic_visit(node)
        self.loop_depth -= 1

    def visit_For(self, node: ast.For) -> None:
        self._visit_loop(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self._visit_loop(node)

    def visit_While(self, node: ast.While) -> None:
        self._visit_loop(node)

    def visit_Call(self, node: ast.Call) -> None:
        dotted = _call_dotted_name(node)
        end_line = getattr(node, "end_lineno", node.lineno) or node.lineno

        if self.in_async and dotted in _BLOCKING_CALLS_IN_ASYNC:
            self.signals.append(
                RawSignal(
                    engine_name="performance_static",
                    rule_id="PERF-BLOCKING-ASYNC",
                    category="performance",
                    title=f"Blocking call '{dotted}' inside async function",
                    severity=Severity.MEDIUM,
                    confidence=0.88,
                    file_path=self.rel_path,
                    start_line=node.lineno,
                    end_line=end_line,
                    description=(
                        f"Static estimate: synchronous blocking call '{dotted}' inside an async coroutine "
                        "blocks the event loop for all concurrent tasks."
                    ),
                    impact="Stalls event-loop concurrency and increases tail latency under load.",
                    evidence_source=EvidenceSourceType.AST,
                    evidence_summary=f"AsyncFunctionDef invokes blocking '{dotted}' at line {node.lineno}.",
                    code_snippet=extract_code_snippet(self.file_path, node.lineno, end_line),
                    verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                    metadata={"static_estimate": True, "call": dotted},
                )
            )

        if self.loop_depth >= 1 and isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            receiver = ""
            if isinstance(node.func.value, ast.Name):
                receiver = node.func.value.id.lower()
            if attr in _QUERY_METHOD_NAMES and any(
                hint in receiver for hint in ("db", "session", "conn", "cursor", "repo", "orm")
            ):
                self.signals.append(
                    RawSignal(
                        engine_name="performance_static",
                        rule_id="PERF-N-PLUS-ONE",
                        category="performance",
                        title=f"Potential N+1 query pattern ('{receiver}.{attr}' inside loop)",
                        severity=Severity.MEDIUM,
                        confidence=0.76,
                        file_path=self.rel_path,
                        start_line=node.lineno,
                        end_line=end_line,
                        description=(
                            f"Static estimate: database/session call '{receiver}.{attr}()' appears inside a loop, "
                            "which may issue N+1 round-trips."
                        ),
                        impact="Linear growth in database round-trips with collection size.",
                        evidence_source=EvidenceSourceType.AST,
                        evidence_summary=f"Call '{receiver}.{attr}' inside loop at line {node.lineno}.",
                        code_snippet=extract_code_snippet(self.file_path, node.lineno, end_line),
                        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                        metadata={"static_estimate": True, "call": f"{receiver}.{attr}"},
                    )
                )

        self.generic_visit(node)


def run_static_performance_analysis(project_root: Path) -> list[RawSignal]:
    """Scan Python files for static performance anti-patterns."""
    signals: list[RawSignal] = []
    for py_file in iter_python_files(project_root):
        rel_path = py_file.relative_to(project_root).as_posix()
        source = py_file.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(source, filename=rel_path)
        except SyntaxError:
            continue
        visitor = _PerfVisitor(py_file, rel_path)
        visitor.visit(tree)
        signals.extend(visitor.signals)
    return signals
