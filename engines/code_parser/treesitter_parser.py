"""Tree-sitter CST parser for incremental, error-tolerant multi-language code understanding."""

from dataclasses import dataclass, field
from pathlib import Path

import tree_sitter_python as tspython
from tree_sitter import Language, Node, Parser

from engines.signals import iter_python_files


@dataclass
class TreeSitterFileAnalysis:
    file_path: str
    has_syntax_errors: bool
    error_nodes: list[dict] = field(default_factory=list)
    functions: list[dict] = field(default_factory=list)
    classes: list[dict] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)


_PY_LANGUAGE = Language(tspython.language())


def _walk_cst(node: Node, source_bytes: bytes, out: TreeSitterFileAnalysis) -> None:
    if node.type == "ERROR" or node.is_missing:
        out.has_syntax_errors = True
        out.error_nodes.append(
            {
                "start_line": node.start_point.row + 1,
                "end_line": node.end_point.row + 1,
                "type": "MISSING" if node.is_missing else "ERROR",
            }
        )
    elif node.type == "function_definition":
        name_node = node.child_by_field_name("name")
        if name_node is not None:
            name = source_bytes[name_node.start_byte : name_node.end_byte].decode(
                "utf-8", errors="replace"
            )
            out.functions.append(
                {
                    "name": name,
                    "start_line": node.start_point.row + 1,
                    "end_line": node.end_point.row + 1,
                }
            )
    elif node.type == "class_definition":
        name_node = node.child_by_field_name("name")
        if name_node is not None:
            name = source_bytes[name_node.start_byte : name_node.end_byte].decode(
                "utf-8", errors="replace"
            )
            out.classes.append(
                {
                    "name": name,
                    "start_line": node.start_point.row + 1,
                    "end_line": node.end_point.row + 1,
                }
            )
    elif node.type == "call":
        fn_node = node.child_by_field_name("function")
        if fn_node is not None:
            fn_name = source_bytes[fn_node.start_byte : fn_node.end_byte].decode(
                "utf-8", errors="replace"
            )
            if fn_name and fn_name not in out.calls:
                out.calls.append(fn_name)

    for child in node.children:
        _walk_cst(child, source_bytes, out)


def parse_with_treesitter(project_root: Path) -> list[TreeSitterFileAnalysis]:
    """Parse Python files via Tree-sitter CST to extract spans, calls, and error nodes."""
    parser = Parser(_PY_LANGUAGE)
    results: list[TreeSitterFileAnalysis] = []

    for py_file in iter_python_files(project_root):
        rel_path = py_file.relative_to(project_root).as_posix()
        source_bytes = py_file.read_bytes()
        tree = parser.parse(source_bytes)
        analysis = TreeSitterFileAnalysis(
            file_path=rel_path,
            has_syntax_errors=tree.root_node.has_error,
        )
        _walk_cst(tree.root_node, source_bytes, analysis)
        results.append(analysis)

    return results
