"""Python AST parser, syntax error detector, symbol extractor, and structural checks."""

import ast
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.signals import RawSignal, extract_code_snippet, iter_python_files


@dataclass
class ParsedFileSummary:
    file_path: str
    line_count: int
    sha256: str
    syntax_valid: bool
    functions: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)


class _StructuralVisitor(ast.NodeVisitor):
    """Collects symbols and detects deterministic Python AST bug/reliability patterns."""

    def __init__(self, file_path: Path, rel_path: str) -> None:
        self.file_path = file_path
        self.rel_path = rel_path
        self.functions: list[str] = []
        self.classes: list[str] = []
        self.imports: list[str] = []
        self.signals: list[RawSignal] = []

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append(alias.name)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        for alias in node.names:
            self.imports.append(f"{module}.{alias.name}" if module else alias.name)
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.classes.append(node.name)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.functions.append(node.name)
        self._check_mutable_defaults(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.functions.append(node.name)
        self._check_mutable_defaults(node)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is None:
            end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
            self.signals.append(
                RawSignal(
                    engine_name="code_parser",
                    rule_id="PY-BARE-EXCEPT",
                    category="error_handling",
                    title="Bare except clause catches system-exiting exceptions",
                    severity=Severity.MEDIUM,
                    confidence=0.95,
                    file_path=self.rel_path,
                    start_line=node.lineno,
                    end_line=end_line,
                    description=(
                        "Using a bare 'except:' clause catches BaseException subclasses including "
                        "KeyboardInterrupt and SystemExit, masking unexpected failures."
                    ),
                    impact="Makes shutdown signals harder to handle and hides real runtime exceptions.",
                    evidence_source=EvidenceSourceType.AST,
                    evidence_summary="AST ExceptHandler node has type=None (bare except).",
                    code_snippet=extract_code_snippet(self.file_path, node.lineno, node.lineno),
                    verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                )
            )
        self.generic_visit(node)

    def visit_Dict(self, node: ast.Dict) -> None:
        seen_keys: dict[object, int] = {}
        for key_node in node.keys:
            if isinstance(key_node, ast.Constant):
                val = key_node.value
                # Distinguish bool vs int in Python dicts (True == 1)
                typed_key = (type(val), val) if isinstance(val, (bool, int)) else val
                if typed_key in seen_keys:
                    self.signals.append(
                        RawSignal(
                            engine_name="code_parser",
                            rule_id="PY-DUPLICATE-DICT-KEY",
                            category="logic_error",
                            title=f"Duplicate dictionary key {val!r}",
                            severity=Severity.HIGH,
                            confidence=0.98,
                            file_path=self.rel_path,
                            start_line=key_node.lineno,
                            end_line=getattr(key_node, "end_lineno", key_node.lineno) or key_node.lineno,
                            description=(
                                f"Dictionary literal defines key {val!r} at line {seen_keys[typed_key]} "
                                f"and overwrites it at line {key_node.lineno}."
                            ),
                            impact="The earlier key-value pair is silently discarded at runtime.",
                            evidence_source=EvidenceSourceType.AST,
                            evidence_summary=(
                                f"AST Dict contains duplicate constant key {val!r} at lines "
                                f"{seen_keys[typed_key]} and {key_node.lineno}."
                            ),
                            code_snippet=extract_code_snippet(self.file_path, key_node.lineno, key_node.lineno),
                            verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                        )
                    )
                else:
                    seen_keys[typed_key] = key_node.lineno
        self.generic_visit(node)

    def _check_mutable_defaults(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        all_defaults = list(node.args.defaults) + [
            d for d in node.args.kw_defaults if d is not None
        ]
        for default_node in all_defaults:
            if isinstance(default_node, (ast.List, ast.Dict, ast.Set)):
                end_line = getattr(default_node, "end_lineno", default_node.lineno) or default_node.lineno
                self.signals.append(
                    RawSignal(
                        engine_name="code_parser",
                        rule_id="PY-MUTABLE-DEFAULT",
                        category="bug_risk",
                        title=f"Mutable default argument in function '{node.name}'",
                        severity=Severity.MEDIUM,
                        confidence=0.95,
                        file_path=self.rel_path,
                        start_line=default_node.lineno,
                        end_line=end_line,
                        description=(
                            f"Function '{node.name}' uses a mutable literal default argument "
                            f"({type(default_node).__name__}). Default values are evaluated once at "
                            "definition time and shared across all calls."
                        ),
                        impact="State can leak unexpectedly between separate function invocations.",
                        evidence_source=EvidenceSourceType.AST,
                        evidence_summary=(
                            f"AST {type(node).__name__} '{node.name}' binds a literal "
                            f"{type(default_node).__name__} as a parameter default."
                        ),
                        code_snippet=extract_code_snippet(
                            self.file_path, default_node.lineno, end_line
                        ),
                        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                    )
                )


def parse_python_project(project_root: Path) -> tuple[list[ParsedFileSummary], list[RawSignal]]:
    """Parse all Python files under project_root, emitting syntax and AST signals."""
    summaries: list[ParsedFileSummary] = []
    signals: list[RawSignal] = []

    for py_file in iter_python_files(project_root):
        rel_path = py_file.relative_to(project_root).as_posix()
        raw_bytes = py_file.read_bytes()
        digest = hashlib.sha256(raw_bytes).hexdigest()
        source = raw_bytes.decode("utf-8", errors="replace")
        line_count = len(source.splitlines())

        try:
            tree = ast.parse(source, filename=rel_path)
        except SyntaxError as exc:
            err_line = max(1, exc.lineno or 1)
            summaries.append(
                ParsedFileSummary(
                    file_path=rel_path,
                    line_count=line_count,
                    sha256=digest,
                    syntax_valid=False,
                )
            )
            signals.append(
                RawSignal(
                    engine_name="code_parser",
                    rule_id="PY-SYNTAX",
                    category="syntax_error",
                    title=f"Python syntax error: {exc.msg}",
                    severity=Severity.HIGH,
                    confidence=1.0,
                    file_path=rel_path,
                    start_line=err_line,
                    end_line=err_line,
                    description=(
                        f"Python failed to parse '{rel_path}' at line {err_line}"
                        + (f", column {exc.offset}" if exc.offset else "")
                        + f": {exc.msg}."
                    ),
                    impact="Module cannot be imported or executed until syntax is corrected.",
                    evidence_source=EvidenceSourceType.AST,
                    evidence_summary=f"ast.parse raised {type(exc).__name__}: {exc.msg} at line {err_line}",
                    code_snippet=extract_code_snippet(py_file, err_line, err_line),
                    verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                    metadata={"offset": exc.offset, "text": exc.text},
                )
            )
            continue

        visitor = _StructuralVisitor(py_file, rel_path)
        visitor.visit(tree)
        summaries.append(
            ParsedFileSummary(
                file_path=rel_path,
                line_count=line_count,
                sha256=digest,
                syntax_valid=True,
                functions=visitor.functions,
                classes=visitor.classes,
                imports=sorted(set(visitor.imports)),
            )
        )
        signals.extend(visitor.signals)

    return summaries, signals
