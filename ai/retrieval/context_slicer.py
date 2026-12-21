"""AST symbol lookup, targeted file/line slicing, and truncation tracking."""

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

from backend.core.errors import BadRequestError, NotFoundError
from engines.redaction import redact_secrets_in_text
from engines.signals import iter_python_files


@dataclass
class CodeSlice:
    file_path: str
    start_line: int
    end_line: int
    symbol: str | None
    excerpt: str
    total_lines: int


@dataclass
class RetrievalBundle:
    slices: list[CodeSlice] = field(default_factory=list)
    symbols_index: list[dict] = field(default_factory=list)
    truncated: bool = False
    truncated_files: list[str] = field(default_factory=list)
    total_chars: int = 0


def read_redacted_source_file(project_dir: Path, rel_path: str) -> tuple[str, int]:
    """Safely read a source file inside project_dir with path-traversal protection and secret redaction."""
    normalized = rel_path.replace("\\", "/").strip("/")
    if not normalized or ".." in Path(normalized).parts:
        raise BadRequestError("Invalid relative file path.")

    root = project_dir.resolve()
    target = (root / normalized).resolve()
    if not target.is_relative_to(root):
        raise BadRequestError("File path escapes review snapshot.")
    if not target.exists() or not target.is_file():
        raise NotFoundError(f"File '{rel_path}' not found in review snapshot.")

    raw = target.read_text(encoding="utf-8", errors="replace")
    redacted = redact_secrets_in_text(raw)
    line_count = len(redacted.splitlines())
    return redacted, line_count


def _extract_symbols(rel_path: str, source: str) -> list[dict]:
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError:
        return []

    symbols: list[dict] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
            symbols.append(
                {
                    "file_path": rel_path,
                    "name": node.name,
                    "kind": "class" if isinstance(node, ast.ClassDef) else "function",
                    "start_line": node.lineno,
                    "end_line": end_line,
                }
            )
    return symbols


def retrieve_relevant_context(
    *,
    project_dir: Path,
    query: str,
    target_file: str | None = None,
    target_line: int | None = None,
    max_chars: int = 14000,
) -> RetrievalBundle:
    """Select relevant AST symbol windows or files within max_chars, disclosing truncation."""
    tokens = {t.lower() for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]{1,}", query)}
    py_files = iter_python_files(project_dir)

    all_symbols: list[dict] = []
    candidates: list[tuple[int, str, int, int, str | None, str]] = []

    for py_file in py_files:
        rel_path = py_file.relative_to(project_dir).as_posix()
        redacted = redact_secrets_in_text(py_file.read_text(encoding="utf-8", errors="replace"))
        lines = redacted.splitlines()
        total_lines = len(lines)
        symbols = _extract_symbols(rel_path, redacted)
        all_symbols.extend(symbols)

        # Priority 1: explicit target file / line window
        if target_file and rel_path == target_file:
            lo = max(1, (target_line or 1) - 15)
            hi = min(max(1, total_lines), (target_line or 1) + 25)
            excerpt = "\n".join(f"{ln:4d} | {lines[ln - 1]}" for ln in range(lo, hi + 1)) if lines else ""
            candidates.append((1000, rel_path, lo, hi, None, excerpt))
            continue

        # Priority 2: matching symbol names in query
        matched_sym = [s for s in symbols if s["name"].lower() in tokens]
        if matched_sym:
            for sym in matched_sym[:3]:
                lo = max(1, sym["start_line"] - 2)
                hi = min(max(1, total_lines), sym["end_line"] + 2)
                excerpt = "\n".join(f"{ln:4d} | {lines[ln - 1]}" for ln in range(lo, hi + 1))
                candidates.append((500, rel_path, lo, hi, sym["name"], excerpt))
            continue

        # Priority 3: file path or identifier hits
        score = 10
        if Path(rel_path).stem.lower() in tokens or rel_path.lower() in query.lower():
            score += 200
        lowered_src = redacted.lower()
        score += sum(5 for t in tokens if t in lowered_src)

        lo = 1
        hi = min(max(1, total_lines), 80)
        excerpt = "\n".join(f"{ln:4d} | {lines[ln - 1]}" for ln in range(lo, hi + 1)) if lines else ""
        if total_lines > 80:
            excerpt += "\n# [TRUNCATED: remaining lines omitted for context budget]"
        candidates.append((score, rel_path, lo, hi, None, excerpt))

    candidates.sort(key=lambda c: (-c[0], c[1], c[2]))

    bundle = RetrievalBundle(symbols_index=all_symbols)
    for _score, rel_path, lo, hi, sym_name, excerpt in candidates:
        total_lines = len(
            (project_dir / rel_path).read_text(encoding="utf-8", errors="replace").splitlines()
        )
        if bundle.total_chars + len(excerpt) > max_chars and bundle.slices:
            bundle.truncated = True
            if rel_path not in bundle.truncated_files:
                bundle.truncated_files.append(rel_path)
            continue
        if hi < total_lines:
            bundle.truncated = True
            if rel_path not in bundle.truncated_files:
                bundle.truncated_files.append(rel_path)

        bundle.slices.append(
            CodeSlice(
                file_path=rel_path,
                start_line=lo,
                end_line=hi,
                symbol=sym_name,
                excerpt=excerpt,
                total_lines=total_lines,
            )
        )
        bundle.total_chars += len(excerpt)

    return bundle
