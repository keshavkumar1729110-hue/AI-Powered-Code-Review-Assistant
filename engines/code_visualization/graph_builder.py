"""Engine 11: Static call graph, dependency graph, CFG, and intra-procedural data-flow builder."""

import ast
from pathlib import Path
from typing import Any

from backend.db.models import Finding
from engines.code_parser.dependency_graph import build_dependency_graph
from engines.code_parser.python_ast import parse_python_project
from engines.signals import iter_python_files

_SEVERITY_ORDER = {"critical": 5, "high": 4, "medium": 3, "low": 2, "info": 1}
_DANGEROUS_SINKS = {"eval", "exec", "subprocess.run", "subprocess.Popen", "os.system", "open"}


def _dotted_call(node: ast.Call) -> str:
    parts: list[str] = []
    cur: ast.AST = node.func
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    return ".".join(reversed(parts))


def _max_severity_for_findings(items: list[Finding]) -> str | None:
    if not items:
        return None
    return max((f.severity.value for f in items), key=lambda s: _SEVERITY_ORDER.get(s, 0))


def _build_cfg_for_function(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    file_findings: list[Finding],
) -> dict[str, Any]:
    """Construct a structured control-flow graph with guaranteed vs conditional branches."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    counter = 0

    def _next_id(prefix: str) -> str:
        nonlocal counter
        counter += 1
        return f"{prefix}_{counter}"

    def _matching_findings(start_line: int, end_line: int) -> list[dict[str, Any]]:
        matched = []
        for f in file_findings:
            if not (f.end_line < start_line or f.start_line > end_line):
                matched.append(
                    {
                        "id": str(f.id),
                        "code": f.code,
                        "title": f.title,
                        "severity": f.severity.value,
                    }
                )
        return matched

    entry_id = _next_id("entry")
    nodes.append(
        {
            "id": entry_id,
            "kind": "entry",
            "label": f"def {fn_node.name}(...)",
            "start_line": fn_node.lineno,
            "end_line": fn_node.lineno,
            "findings": _matching_findings(fn_node.lineno, fn_node.lineno),
        }
    )

    exit_id = _next_id("exit")
    nodes.append(
        {
            "id": exit_id,
            "kind": "exit",
            "label": "exit",
            "start_line": getattr(fn_node, "end_lineno", fn_node.lineno) or fn_node.lineno,
            "end_line": getattr(fn_node, "end_lineno", fn_node.lineno) or fn_node.lineno,
            "findings": [],
        }
    )

    def _walk_block(stmts: list[ast.stmt], prev_ids: list[str], edge_kind: str = "guaranteed", edge_label: str = "next") -> list[str]:
        frontier = list(prev_ids)
        cur_kind = edge_kind
        cur_label = edge_label

        for stmt in stmts:
            end_ln = getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno
            f_matches = _matching_findings(stmt.lineno, end_ln)

            if isinstance(stmt, ast.If):
                cond_id = _next_id("if")
                cond_src = ast.unparse(stmt.test) if hasattr(ast, "unparse") else "condition"
                nodes.append(
                    {
                        "id": cond_id,
                        "kind": "branch",
                        "label": f"if {cond_src[:48]}",
                        "start_line": stmt.lineno,
                        "end_line": stmt.lineno,
                        "findings": _matching_findings(stmt.lineno, stmt.lineno),
                    }
                )
                for p in frontier:
                    edges.append({"source": p, "target": cond_id, "kind": cur_kind, "label": cur_label})

                then_tails = _walk_block(stmt.body, [cond_id], "conditional", "True")
                if stmt.orelse:
                    else_tails = _walk_block(stmt.orelse, [cond_id], "conditional", "False")
                    frontier = then_tails + else_tails
                else:
                    frontier = then_tails + [cond_id]
                cur_kind = "guaranteed"
                cur_label = "merge"

            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                loop_id = _next_id("loop")
                loop_lbl = (
                    f"for {ast.unparse(stmt.target)} in ..."
                    if isinstance(stmt, (ast.For, ast.AsyncFor))
                    else f"while {ast.unparse(stmt.test)[:40]}"
                )
                nodes.append(
                    {
                        "id": loop_id,
                        "kind": "loop",
                        "label": loop_lbl,
                        "start_line": stmt.lineno,
                        "end_line": stmt.lineno,
                        "findings": _matching_findings(stmt.lineno, stmt.lineno),
                    }
                )
                for p in frontier:
                    edges.append({"source": p, "target": loop_id, "kind": cur_kind, "label": cur_label})
                body_tails = _walk_block(stmt.body, [loop_id], "conditional", "iterate")
                for bt in body_tails:
                    edges.append({"source": bt, "target": loop_id, "kind": "conditional", "label": "loop_back"})
                frontier = [loop_id]
                cur_kind = "conditional"
                cur_label = "loop_exit"

            elif isinstance(stmt, ast.Try):
                try_id = _next_id("try")
                nodes.append(
                    {
                        "id": try_id,
                        "kind": "try",
                        "label": "try:",
                        "start_line": stmt.lineno,
                        "end_line": stmt.lineno,
                        "findings": [],
                    }
                )
                for p in frontier:
                    edges.append({"source": p, "target": try_id, "kind": cur_kind, "label": cur_label})
                try_tails = _walk_block(stmt.body, [try_id], "guaranteed", "try_body")
                all_tails = list(try_tails)
                for handler in stmt.handlers:
                    h_end = getattr(handler, "end_lineno", handler.lineno) or handler.lineno
                    h_lbl = f"except {ast.unparse(handler.type) if handler.type else ''}:"
                    h_id = _next_id("except")
                    nodes.append(
                        {
                            "id": h_id,
                            "kind": "except",
                            "label": h_lbl.strip(),
                            "start_line": handler.lineno,
                            "end_line": handler.lineno,
                            "findings": _matching_findings(handler.lineno, handler.lineno),
                        }
                    )
                    edges.append({"source": try_id, "target": h_id, "kind": "conditional", "label": "exception"})
                    h_tails = _walk_block(handler.body, [h_id], "guaranteed", "handle")
                    all_tails.extend(h_tails)
                    if not h_tails and h_end:
                        all_tails.append(h_id)
                frontier = all_tails
                cur_kind = "guaranteed"
                cur_label = "next"

            elif isinstance(stmt, (ast.Return, ast.Raise)):
                term_id = _next_id("term")
                lbl = ast.unparse(stmt)[:52] if hasattr(ast, "unparse") else type(stmt).__name__
                nodes.append(
                    {
                        "id": term_id,
                        "kind": "return" if isinstance(stmt, ast.Return) else "raise",
                        "label": lbl,
                        "start_line": stmt.lineno,
                        "end_line": end_ln,
                        "findings": f_matches,
                    }
                )
                for p in frontier:
                    edges.append({"source": p, "target": term_id, "kind": cur_kind, "label": cur_label})
                edges.append({"source": term_id, "target": exit_id, "kind": "guaranteed", "label": "return"})
                frontier = []
                break

            else:
                st_id = _next_id("stmt")
                lbl = ast.unparse(stmt)[:52] if hasattr(ast, "unparse") else type(stmt).__name__
                nodes.append(
                    {
                        "id": st_id,
                        "kind": "statement",
                        "label": lbl,
                        "start_line": stmt.lineno,
                        "end_line": end_ln,
                        "findings": f_matches,
                    }
                )
                for p in frontier:
                    edges.append({"source": p, "target": st_id, "kind": cur_kind, "label": cur_label})
                frontier = [st_id]
                cur_kind = "guaranteed"
                cur_label = "next"

        return frontier

    tails = _walk_block(fn_node.body, [entry_id])
    for t in tails:
        edges.append({"source": t, "target": exit_id, "kind": "guaranteed", "label": "fallthrough"})

    failure_nodes = [n["id"] for n in nodes if n["findings"]]
    verified_nodes = [n["id"] for n in nodes if not n["findings"]]

    return {
        "function_name": fn_node.name,
        "nodes": nodes,
        "edges": edges,
        "failure_path_node_ids": failure_nodes,
        "verified_path_node_ids": verified_nodes,
        "note": "Static CFG projection (marks conditional vs guaranteed branches; not a live debugger).",
    }


def _build_data_flow_for_function(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    file_findings: list[Finding],
) -> dict[str, Any]:
    """Trace intra-procedural variable definitions, uses, and dangerous/finding sinks."""
    defs: dict[str, list[int]] = {}
    for arg in list(fn_node.args.posonlyargs) + list(fn_node.args.args) + list(fn_node.args.kwonlyargs):
        defs.setdefault(arg.arg, []).append(fn_node.lineno)

    data_edges: list[dict[str, Any]] = []
    finding_lines = {
        ln
        for f in file_findings
        for ln in range(f.start_line, f.end_line + 1)
    }

    for node in ast.walk(fn_node):
        if isinstance(node, ast.Assign):
            rhs_names = [
                n.id for n in ast.walk(node.value) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
            ]
            for target in node.targets:
                if isinstance(target, ast.Name):
                    for src_name in rhs_names:
                        if src_name in defs:
                            data_edges.append(
                                {
                                    "variable": src_name,
                                    "target_variable": target.id,
                                    "from_line": defs[src_name][-1],
                                    "to_line": node.lineno,
                                    "kind": "assign_flow",
                                }
                            )
                    defs.setdefault(target.id, []).append(node.lineno)

        elif isinstance(node, ast.Call):
            callee = _dotted_call(node)
            is_sink = callee in _DANGEROUS_SINKS or node.lineno in finding_lines
            for arg_node in list(node.args) + [kw.value for kw in node.keywords]:
                for sub in ast.walk(arg_node):
                    if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load) and sub.id in defs:
                        data_edges.append(
                            {
                                "variable": sub.id,
                                "target_variable": callee or "call",
                                "from_line": defs[sub.id][-1],
                                "to_line": node.lineno,
                                "kind": "sink_flow" if is_sink else "call_use",
                            }
                        )

    return {
        "supported": True,
        "scope": "intra_procedural_python_ast",
        "defined_variables": sorted(defs.keys()),
        "edges": data_edges,
    }


def build_execution_visualization(
    *,
    project_dir: Path,
    findings: list[Finding],
    file_path: str | None = None,
    function_name: str | None = None,
    finding_id: str | None = None,
) -> dict[str, Any]:
    """Build module dependency graph, function call graph, CFG, and data-flow payloads."""
    parsed_files, _ = parse_python_project(project_dir)
    dep_graph = build_dependency_graph(parsed_files)

    findings_by_file: dict[str, list[Finding]] = {}
    target_finding: Finding | None = None
    for f in findings:
        findings_by_file.setdefault(f.file_path, []).append(f)
        if finding_id and str(f.id) == finding_id:
            target_finding = f

    if target_finding is not None and not file_path:
        file_path = target_finding.file_path

    # Parse all functions & call relationships across project
    fn_inventory: list[dict[str, Any]] = []
    fn_ast_map: dict[tuple[str, str], ast.FunctionDef | ast.AsyncFunctionDef] = {}
    name_to_ids: dict[str, list[str]] = {}
    call_edges: list[dict[str, Any]] = []
    raw_calls_by_fn: list[tuple[str, str, int]] = []

    for py_file in iter_python_files(project_dir):
        rel = py_file.relative_to(project_dir).as_posix()
        src = py_file.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError:
            continue

        file_findings = findings_by_file.get(rel, [])
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end_ln = getattr(node, "end_lineno", node.lineno) or node.lineno
                fn_id = f"{rel}::{node.name}"
                fn_ast_map[(rel, node.name)] = node
                name_to_ids.setdefault(node.name, []).append(fn_id)

                fn_findings = [
                    f
                    for f in file_findings
                    if not (f.end_line < node.lineno or f.start_line > end_ln)
                ]
                fn_inventory.append(
                    {
                        "id": fn_id,
                        "file_path": rel,
                        "name": node.name,
                        "start_line": node.lineno,
                        "end_line": end_ln,
                        "is_async": isinstance(node, ast.AsyncFunctionDef),
                        "findings_count": len(fn_findings),
                        "max_severity": _max_severity_for_findings(fn_findings),
                    }
                )
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call):
                        callee = _dotted_call(sub)
                        if callee:
                            raw_calls_by_fn.append((fn_id, callee, sub.lineno))

    seen_call_edges: set[tuple[str, str, int]] = set()
    for caller_id, callee_dotted, call_line in raw_calls_by_fn:
        short = callee_dotted.split(".")[-1]
        targets = name_to_ids.get(short, [])
        if targets:
            for tgt in targets:
                if tgt != caller_id and (caller_id, tgt, call_line) not in seen_call_edges:
                    seen_call_edges.add((caller_id, tgt, call_line))
                    call_edges.append(
                        {
                            "source": caller_id,
                            "target": tgt,
                            "callee_name": callee_dotted,
                            "line": call_line,
                            "resolved": True,
                        }
                    )

    # Select function for CFG & Data-Flow
    selected_key: tuple[str, str] | None = None
    if file_path and function_name and (file_path, function_name) in fn_ast_map:
        selected_key = (file_path, function_name)
    elif target_finding is not None:
        for inv in fn_inventory:
            if (
                inv["file_path"] == target_finding.file_path
                and inv["start_line"] <= target_finding.start_line <= inv["end_line"]
            ):
                selected_key = (inv["file_path"], inv["name"])
                break
    elif file_path:
        for inv in fn_inventory:
            if inv["file_path"] == file_path:
                selected_key = (inv["file_path"], inv["name"])
                break

    if selected_key is None and fn_inventory:
        # Prefer first function with findings, else first function overall
        with_findings = [inv for inv in fn_inventory if inv["findings_count"] > 0]
        pick = with_findings[0] if with_findings else fn_inventory[0]
        selected_key = (pick["file_path"], pick["name"])

    cfg_payload: dict[str, Any] | None = None
    data_flow_payload: dict[str, Any] = {"supported": False, "edges": [], "defined_variables": []}
    if selected_key is not None:
        sel_file, _sel_fn = selected_key
        fn_node = fn_ast_map[selected_key]
        cfg_payload = _build_cfg_for_function(fn_node, findings_by_file.get(sel_file, []))
        data_flow_payload = _build_data_flow_for_function(fn_node, findings_by_file.get(sel_file, []))

    dep_nodes = [
        {
            "id": n,
            "label": n,
            "findings_count": len(findings_by_file.get(n, [])),
            "max_severity": _max_severity_for_findings(findings_by_file.get(n, [])),
        }
        for n in dep_graph.nodes
    ]

    return {
        "selected_target": (
            {"file_path": selected_key[0], "function_name": selected_key[1]}
            if selected_key
            else None
        ),
        "dependency_graph": {
            "nodes": dep_nodes,
            "edges": dep_graph.edges,
            "circular_dependencies": dep_graph.circular_dependencies,
        },
        "call_graph": {
            "nodes": fn_inventory,
            "edges": call_edges,
        },
        "functions": fn_inventory,
        "cfg": cfg_payload,
        "data_flow": data_flow_payload,
    }
