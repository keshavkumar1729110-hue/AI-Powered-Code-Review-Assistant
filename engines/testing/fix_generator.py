"""Candidate diff patch and pytest reproduction-test generator (deterministic + optional LLM)."""

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from ai.model_router.provider import ModelRouter
from ai.prompts.security import build_hardened_system_prompt, wrap_untrusted_code
from backend.db.models import Finding
from engines.testing.patch_applier import (
    PatchApplyError,
    apply_single_file_diff,
    generate_unified_diff,
    parse_file_diffs,
)


@dataclass
class ProposedFixCandidate:
    diff_patch: str
    explanation: str
    generated_test_code: str | None
    target_file: str


def _module_import_name(rel_path: str) -> str:
    p = Path(rel_path)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _is_valid_import_name(mod_name: str) -> bool:
    return bool(mod_name) and all(part.isidentifier() for part in mod_name.split("."))


def _insert_import_if_missing(lines: list[str], source: str, module_name: str) -> list[str]:
    if re.search(rf"^\s*(?:import\s+{re.escape(module_name)}\b|from\s+{re.escape(module_name)}\s+import\b)", source, re.MULTILINE):
        return lines
    insert_idx = 0
    try:
        tree = ast.parse(source)
        # Skip module docstring
        body = tree.body
        idx = 0
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            insert_idx = getattr(body[0], "end_lineno", body[0].lineno) or body[0].lineno
            idx = 1
        # Place after any `from __future__ import ...` statements
        while idx < len(body) and isinstance(body[idx], ast.ImportFrom) and body[idx].module == "__future__":
            insert_idx = getattr(body[idx], "end_lineno", body[idx].lineno) or body[idx].lineno
            idx += 1
    except SyntaxError:
        insert_idx = 0
    return lines[:insert_idx] + [f"import {module_name}\n"] + lines[insert_idx:]


def _finalize_candidate(
    *,
    file_path: str,
    source: str,
    patched: str,
    explanation: str,
    generated_test_code: str | None,
) -> ProposedFixCandidate | None:
    try:
        ast.parse(patched, filename=file_path)
    except SyntaxError:
        return None

    diff = generate_unified_diff(file_path, source, patched)
    if not diff:
        return None

    try:
        file_diffs = parse_file_diffs(diff)
        first_diff = next(iter(file_diffs.values()))
        apply_single_file_diff(source, first_diff)
    except PatchApplyError:
        return None

    return ProposedFixCandidate(
        diff_patch=diff,
        explanation=explanation,
        generated_test_code=generated_test_code,
        target_file=file_path,
    )


def _find_enclosing_function(source: str, target_line: int) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    best: ast.FunctionDef | ast.AsyncFunctionDef | None = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            if node.lineno <= target_line <= end and (best is None or node.lineno >= best.lineno):
                best = node
    return best


def _safe_test_suffix(code: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", code.lower()).strip("_") or "fix"


def _find_block_containing_line(
    tree: ast.AST, target_line: int
) -> tuple[list[ast.stmt], int] | None:
    """Return the innermost statement list and index containing target_line."""
    best: tuple[list[ast.stmt], int, int] | None = None

    def _visit(stmts: list[ast.stmt]) -> None:
        nonlocal best
        for i, stmt in enumerate(stmts):
            start = stmt.lineno
            end = getattr(stmt, "end_lineno", start) or start
            if start <= target_line <= end:
                span = end - start
                if best is None or span <= best[2]:
                    best = (stmts, i, span)
            for attr in ("body", "orelse", "finalbody"):
                child = getattr(stmt, attr, None)
                if isinstance(child, list) and child and isinstance(child[0], ast.stmt):
                    _visit(child)
            if isinstance(stmt, ast.Try):
                for h in stmt.handlers:
                    _visit(h.body)

    if isinstance(tree, ast.Module):
        _visit(tree.body)
    return (best[0], best[1]) if best is not None else None


def _fix_bare_except(file_path: str, source: str, finding: Finding) -> ProposedFixCandidate | None:
    lines = source.splitlines(keepends=True)
    idx = finding.start_line - 1
    if not (0 <= idx < len(lines)):
        return None
    line = lines[idx]
    if not re.match(r"^\s*except\s*:\s*(#.*)?$", line):
        return None
    new_line = re.sub(r"^(\s*)except\s*:", r"\1except Exception:", line, count=1)
    patched = "".join(lines[:idx] + [new_line] + lines[idx + 1 :])
    diff = generate_unified_diff(file_path, source, patched)
    if not diff:
        return None

    fn = _find_enclosing_function(source, finding.start_line)
    test_code = (
        "import ast\n"
        "from pathlib import Path\n\n"
        f"def test_no_bare_except_{finding.code.lower().replace('-', '_')}():\n"
        f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
        "    tree = ast.parse(src)\n"
        "    bare = [n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler) and n.type is None]\n"
        "    assert bare == [], 'Bare except clauses must catch Exception explicitly'\n"
    )
    fn_note = f" inside `{fn.name}`" if fn else ""
    return ProposedFixCandidate(
        diff_patch=diff,
        explanation=(
            f"Replaced bare `except:`{fn_note} with `except Exception:` so system-exiting "
            "exceptions (`KeyboardInterrupt`, `SystemExit`) are not unintentionally swallowed."
        ),
        generated_test_code=test_code,
        target_file=file_path,
    )


def _fix_mutable_default(file_path: str, source: str, finding: Finding) -> ProposedFixCandidate | None:
    fn = _find_enclosing_function(source, finding.start_line)
    if fn is None or isinstance(fn, ast.AsyncFunctionDef):
        return None

    lines = source.splitlines(keepends=True)
    def_idx = fn.lineno - 1
    if not (0 <= def_idx < len(lines)):
        return None
    sig_line = lines[def_idx]

    # Support single-line mutable defaults like `def fn(a, items=[]):` or `items={}`
    match = re.search(r"(\b[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\[\s*\]|\{\s*\})", sig_line)
    if not match:
        return None

    param_name, literal = match.group(1), match.group(2).strip()
    new_sig = sig_line[: match.start()] + f"{param_name}=None" + sig_line[match.end() :]
    indent_match = re.match(r"^(\s*)", sig_line)
    base_indent = indent_match.group(1) if indent_match else ""
    body_indent = base_indent + "    "

    insert_at = def_idx + 1
    # Skip docstring if present
    if fn.body and isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant) and isinstance(fn.body[0].value.value, str):
        doc_end = getattr(fn.body[0], "end_lineno", fn.body[0].lineno) or fn.body[0].lineno
        insert_at = doc_end
    if insert_at < len(lines):
        m_body = re.match(r"^(\s+)", lines[insert_at])
        if m_body:
            body_indent = m_body.group(1)

    guard_lines = [
        f"{body_indent}if {param_name} is None:\n",
        f"{body_indent}    {param_name} = {literal}\n",
    ]
    new_lines = lines[:def_idx] + [new_sig] + lines[def_idx + 1 : insert_at] + guard_lines + lines[insert_at:]
    patched = "".join(new_lines)
    try:
        ast.parse(patched)
    except SyntaxError:
        return None

    diff = generate_unified_diff(file_path, source, patched)
    if not diff:
        return None

    mod_name = _module_import_name(file_path)
    pos_count = len(fn.args.posonlyargs) + len(fn.args.args) - len(fn.args.defaults)
    dummy_args = ", ".join(repr(i + 1) for i in range(max(0, pos_count)))
    if _is_valid_import_name(mod_name):
        import_block = f"from {mod_name} import {fn.name}\n\n"
    else:
        import_block = (
            "import importlib.util\n"
            "from pathlib import Path\n\n"
            f"_spec = importlib.util.spec_from_file_location('sentinel_target', Path({file_path!r}))\n"
            "_mod = importlib.util.module_from_spec(_spec)\n"
            "_spec.loader.exec_module(_mod)\n"
            f"{fn.name} = getattr(_mod, {fn.name!r})\n\n"
        )
    test_code = (
        f"{import_block}"
        f"def test_{fn.name}_isolated_default():\n"
        f"    first = {fn.name}({dummy_args})\n"
        f"    second = {fn.name}({dummy_args})\n"
        "    assert first is not second, 'Default mutable container must not be shared across calls'\n"
    )
    return ProposedFixCandidate(
        diff_patch=diff,
        explanation=(
            f"Changed mutable default `{param_name}={literal}` in `{fn.name}` to `{param_name}=None` "
            "and initialized a fresh container inside the function body on each call."
        ),
        generated_test_code=test_code,
        target_file=file_path,
    )


def _fix_subprocess_shell_true(file_path: str, source: str, finding: Finding) -> ProposedFixCandidate | None:
    lines = source.splitlines(keepends=True)
    idx = finding.start_line - 1
    if not (0 <= idx < len(lines)):
        return None
    line = lines[idx]
    if "shell=True" not in line and "shell = True" not in line:
        return None

    new_line = re.sub(r"shell\s*=\s*True", "shell=False", line)
    patched = "".join(lines[:idx] + [new_line] + lines[idx + 1 :])
    diff = generate_unified_diff(file_path, source, patched)
    if not diff:
        return None

    test_code = (
        "import ast\n"
        "from pathlib import Path\n\n"
        f"def test_no_shell_true_{finding.code.lower().replace('-', '_')}():\n"
        f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
        "    tree = ast.parse(src)\n"
        "    for node in ast.walk(tree):\n"
        "        if isinstance(node, ast.Call):\n"
        "            for kw in node.keywords:\n"
        "                if kw.arg == 'shell' and isinstance(kw.value, ast.Constant):\n"
        "                    assert kw.value.value is not True, 'subprocess must not use shell=True'\n"
    )
    return ProposedFixCandidate(
        diff_patch=diff,
        explanation=(
            "Disabled shell invocation (`shell=False`) to prevent OS command injection (CWE-78). "
            "Pass command arguments as a list instead of a shell-interpreted string."
        ),
        generated_test_code=test_code,
        target_file=file_path,
    )


def _fix_unsafe_eval(file_path: str, source: str, finding: Finding) -> ProposedFixCandidate | None:
    lines = source.splitlines(keepends=True)
    idx = finding.start_line - 1
    if not (0 <= idx < len(lines)):
        return None
    line = lines[idx]
    if not re.search(r"\beval\s*\(", line):
        return None

    new_line = re.sub(r"\beval\s*\(", "ast.literal_eval(", line, count=1)
    new_lines = _insert_import_if_missing(lines[:idx] + [new_line] + lines[idx + 1 :], source, "ast")
    patched = "".join(new_lines)
    try:
        ast.parse(patched)
    except SyntaxError:
        return None

    diff = generate_unified_diff(file_path, source, patched)
    test_code = (
        "import ast\n"
        "from pathlib import Path\n\n"
        f"def test_no_unsafe_eval_{finding.code.lower().replace('-', '_')}():\n"
        f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
        "    tree = ast.parse(src)\n"
        "    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'eval']\n"
        "    assert calls == [], 'Use ast.literal_eval instead of eval()'\n"
    )
    return ProposedFixCandidate(
        diff_patch=diff,
        explanation="Replaced unsafe `eval(...)` with `ast.literal_eval(...)` so arbitrary expressions cannot execute.",
        generated_test_code=test_code,
        target_file=file_path,
    )


def _fix_hardcoded_secret(file_path: str, source: str, finding: Finding) -> ProposedFixCandidate | None:
    lines = source.splitlines(keepends=True)
    idx = finding.start_line - 1
    if not (0 <= idx < len(lines)):
        return None
    line = lines[idx]
    match = re.match(r'^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(["\']).*\3(.*)$', line)
    if not match:
        return None

    indent, var_name, _quote, tail = match.groups()
    env_key = var_name.upper()
    new_line = f'{indent}{var_name} = os.environ.get("{env_key}", ""){tail}\n'
    new_lines = _insert_import_if_missing(lines[:idx] + [new_line] + lines[idx + 1 :], source, "os")
    patched = "".join(new_lines)
    try:
        ast.parse(patched)
    except SyntaxError:
        return None

    diff = generate_unified_diff(file_path, source, patched)
    test_code = (
        "import ast\n"
        "from pathlib import Path\n\n"
        f"def test_secret_loaded_from_env_{finding.code.lower().replace('-', '_')}():\n"
        f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
        "    tree = ast.parse(src)\n"
        "    for node in ast.walk(tree):\n"
        f"        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == {var_name!r} for t in node.targets):\n"
        "            assert not isinstance(node.value, ast.Constant), 'Secret must be read from environment, not hardcoded'\n"
    )
    return ProposedFixCandidate(
        diff_patch=diff,
        explanation=(
            f"Removed hardcoded credential assignment to `{var_name}` and replaced it with "
            f"`os.environ.get(\"{env_key}\", \"\")` so secrets are supplied via environment configuration."
        ),
        generated_test_code=test_code,
        target_file=file_path,
    )


def _fix_blocking_async(file_path: str, source: str, finding: Finding) -> ProposedFixCandidate | None:
    lines = source.splitlines(keepends=True)
    idx = finding.start_line - 1
    if not (0 <= idx < len(lines)):
        return None
    line = lines[idx]
    if "time.sleep(" not in line:
        return None

    new_line = line.replace("time.sleep(", "await asyncio.sleep(", 1)
    new_lines = _insert_import_if_missing(lines[:idx] + [new_line] + lines[idx + 1 :], source, "asyncio")
    patched = "".join(new_lines)
    try:
        ast.parse(patched)
    except SyntaxError:
        return None

    diff = generate_unified_diff(file_path, source, patched)
    test_code = (
        "import ast\n"
        "from pathlib import Path\n\n"
        f"def test_no_blocking_sleep_in_async_{finding.code.lower().replace('-', '_')}():\n"
        f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
        "    tree = ast.parse(src)\n"
        "    for node in ast.walk(tree):\n"
        "        if isinstance(node, ast.AsyncFunctionDef):\n"
        "            for sub in ast.walk(node):\n"
        "                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):\n"
        "                    assert not (isinstance(sub.func.value, ast.Name) and sub.func.value.id == 'time' and sub.func.attr == 'sleep')\n"
    )
    return ProposedFixCandidate(
        diff_patch=diff,
        explanation="Replaced blocking `time.sleep(...)` inside an async function with non-blocking `await asyncio.sleep(...)`.",
        generated_test_code=test_code,
        target_file=file_path,
    )


def _detect_sql_placeholder(source: str) -> str:
    uses_sqlite = bool(re.search(r"^\s*(?:import|from)\s+sqlite3\b", source, re.MULTILINE))
    uses_percent = bool(
        re.search(r"^\s*(?:import|from)\s+(?:psycopg2?|pymysql|MySQLdb)\b", source, re.MULTILINE)
    )
    if uses_percent and not uses_sqlite:
        return "%s"
    return "?"


def _parameterize_joined_str(node: ast.JoinedStr, placeholder: str) -> tuple[str, list[str]] | None:
    """Convert an f-string SQL query into a parameterized SQL template and expression list."""
    parts: list[str] = []
    params: list[str] = []
    values = list(node.values)
    idx = 0
    while idx < len(values):
        val = values[idx]
        if isinstance(val, ast.Constant) and isinstance(val.value, str):
            parts.append(val.value)
        elif isinstance(val, ast.FormattedValue):
            expr = ast.unparse(val.value).strip()
            if not expr:
                return None
            # Strip matching quotes immediately surrounding the interpolation, e.g. '{username}' -> ?
            if (
                parts
                and idx + 1 < len(values)
                and isinstance(values[idx + 1], ast.Constant)
                and isinstance(values[idx + 1].value, str)
            ):
                prev_text = parts[-1]
                next_text = values[idx + 1].value
                if (prev_text.endswith("'") and next_text.startswith("'")) or (
                    prev_text.endswith('"') and next_text.startswith('"')
                ):
                    parts[-1] = prev_text[:-1]
                    values[idx + 1] = ast.Constant(value=next_text[1:])
            params.append(expr)
            parts.append(placeholder)
        else:
            return None
        idx += 1
    if not params:
        return None
    return "".join(parts), params


def _format_param_tuple(params: list[str]) -> str:
    if len(params) == 1:
        return f"({params[0]},)"
    return "(" + ", ".join(params) + ")"


def _fix_sql_injection(file_path: str, source: str, finding: Finding) -> ProposedFixCandidate | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    lines = source.splitlines(keepends=True)
    target_line = finding.start_line
    placeholder = _detect_sql_placeholder(source)
    fn = _find_enclosing_function(source, target_line)
    fn_name = fn.name if fn else None
    block_info = _find_block_containing_line(tree, target_line)
    if block_info is None:
        return None
    stmts, stmt_idx = block_info
    stmt = stmts[stmt_idx]

    # Case 1: `query = f"SELECT ..."` followed by `cursor.execute(query)`
    if (
        isinstance(stmt, ast.Assign)
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
        and isinstance(stmt.value, ast.JoinedStr)
        and stmt.lineno == getattr(stmt, "end_lineno", stmt.lineno)
    ):
        var_name = stmt.targets[0].id
        converted = _parameterize_joined_str(stmt.value, placeholder)
        if converted is None:
            return None
        sql_template, params = converted
        exec_stmt_idx: int | None = None
        exec_call: ast.Call | None = None
        for j in range(stmt_idx + 1, len(stmts)):
            cand = stmts[j]
            if isinstance(cand, ast.Expr) and isinstance(cand.value, ast.Call):
                call = cand.value
                if (
                    isinstance(call.func, ast.Attribute)
                    and call.func.attr == "execute"
                    and len(call.args) == 1
                    and isinstance(call.args[0], ast.Name)
                    and call.args[0].id == var_name
                    and not call.keywords
                    and cand.lineno == getattr(cand, "end_lineno", cand.lineno)
                ):
                    exec_stmt_idx = j
                    exec_call = call
                    break
        if exec_stmt_idx is None or exec_call is None:
            return None

        assign_idx = stmt.lineno - 1
        exec_idx = stmts[exec_stmt_idx].lineno - 1
        assign_indent = re.match(r"^(\s*)", lines[assign_idx]).group(1) if re.match(r"^(\s*)", lines[assign_idx]) else ""
        exec_indent = re.match(r"^(\s*)", lines[exec_idx]).group(1) if re.match(r"^(\s*)", lines[exec_idx]) else ""
        exec_target = ast.unparse(exec_call.func)
        param_tuple = _format_param_tuple(params)
        sql_literal = repr(sql_template) if '"' in sql_template and "'" not in sql_template else f'"{sql_template.replace(chr(34), chr(92) + chr(34))}"'

        new_lines = list(lines)
        new_lines[assign_idx] = f"{assign_indent}{var_name} = {sql_literal}\n"
        new_lines[exec_idx] = f"{exec_indent}{exec_target}({var_name}, {param_tuple})\n"
        patched = "".join(new_lines)

        suffix = _safe_test_suffix(finding.code)
        scope_check = (
            f"    target = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == {fn_name!r})\n"
            if fn_name
            else "    target = tree\n"
        )
        test_code = (
            "import ast\n"
            "from pathlib import Path\n\n"
            f"def test_parameterized_sql_{suffix}():\n"
            f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
            "    tree = ast.parse(src)\n"
            f"{scope_check}"
            f"    fstring_sql = [n for n in ast.walk(target) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == {var_name!r} for t in n.targets) and isinstance(n.value, ast.JoinedStr)]\n"
            "    assert fstring_sql == [], 'SQL query must not be constructed with an f-string'\n"
            "    exec_calls = [n for n in ast.walk(target) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'execute']\n"
            "    assert exec_calls and all(len(c.args) >= 2 for c in exec_calls), 'execute() must pass bound parameters'\n"
        )
        fn_note = f" in `{fn_name}`" if fn_name else ""
        return _finalize_candidate(
            file_path=file_path,
            source=source,
            patched=patched,
            explanation=(
                f"Replaced f-string SQL query construction{fn_note} with a parameterized query using "
                f"`{placeholder}` placeholders and bound tuple `{param_tuple}` to prevent SQL injection (CWE-89)."
            ),
            generated_test_code=test_code,
        )

    # Case 2: direct `cursor.execute(f"SELECT ...")`
    if (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Call)
        and isinstance(stmt.value.func, ast.Attribute)
        and stmt.value.func.attr == "execute"
        and len(stmt.value.args) == 1
        and isinstance(stmt.value.args[0], ast.JoinedStr)
        and stmt.lineno == getattr(stmt, "end_lineno", stmt.lineno)
    ):
        call = stmt.value
        converted = _parameterize_joined_str(call.args[0], placeholder)
        if converted is None:
            return None
        sql_template, params = converted
        exec_idx = stmt.lineno - 1
        exec_indent = re.match(r"^(\s*)", lines[exec_idx]).group(1) if re.match(r"^(\s*)", lines[exec_idx]) else ""
        exec_target = ast.unparse(call.func)
        param_tuple = _format_param_tuple(params)
        sql_literal = repr(sql_template) if '"' in sql_template and "'" not in sql_template else f'"{sql_template.replace(chr(34), chr(92) + chr(34))}"'

        new_lines = list(lines)
        new_lines[exec_idx] = f"{exec_indent}{exec_target}({sql_literal}, {param_tuple})\n"
        patched = "".join(new_lines)

        suffix = _safe_test_suffix(finding.code)
        scope_check = (
            f"    target = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == {fn_name!r})\n"
            if fn_name
            else "    target = tree\n"
        )
        test_code = (
            "import ast\n"
            "from pathlib import Path\n\n"
            f"def test_parameterized_sql_{suffix}():\n"
            f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
            "    tree = ast.parse(src)\n"
            f"{scope_check}"
            "    exec_calls = [n for n in ast.walk(target) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'execute']\n"
            "    assert exec_calls and all(len(c.args) >= 2 and not isinstance(c.args[0], ast.JoinedStr) for c in exec_calls), 'execute() must use bound parameters'\n"
        )
        return _finalize_candidate(
            file_path=file_path,
            source=source,
            patched=patched,
            explanation=(
                f"Replaced direct f-string `execute(...)` call with a parameterized query using "
                f"`{placeholder}` placeholders and bound tuple `{param_tuple}` to prevent SQL injection (CWE-89)."
            ),
            generated_test_code=test_code,
        )

    return None


def _fix_weak_hash(file_path: str, source: str, finding: Finding) -> ProposedFixCandidate | None:
    lines = source.splitlines(keepends=True)
    idx = finding.start_line - 1
    if not (0 <= idx < len(lines)):
        return None
    line = lines[idx]

    fn = _find_enclosing_function(source, finding.start_line)
    fn_name = fn.name if fn else None
    suffix = _safe_test_suffix(finding.code)

    # Match `<indent><var> = hashlib.(md5|sha1)(<expr>).hexdigest()`
    pw_assign = re.match(
        r"^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s*=\s*hashlib\.(md5|sha1)\((.+)\)\.hexdigest\(\)\s*(#.*)?$",
        line.rstrip("\r\n"),
    )
    title_low = (finding.title + " " + finding.description).lower()
    if pw_assign:
        indent, var_name, algo, data_expr, comment = pw_assign.groups()
        is_password = (
            "password" in title_low
            or "passwd" in title_low
            or any(k in var_name.lower() for k in ("password", "passwd", "pwd"))
        )
        comment_suffix = f"  {comment}" if comment else ""
        if is_password:
            replacement_lines = [
                f"{indent}_salt = os.urandom(16)\n",
                f"{indent}{var_name} = f\"{{_salt.hex()}}:{{hashlib.pbkdf2_hmac('sha256', {data_expr.strip()}, _salt, 260_000).hex()}}\"{comment_suffix}\n",
            ]
            new_lines = _insert_import_if_missing(
                lines[:idx] + replacement_lines + lines[idx + 1 :], source, "os"
            )
            explanation = (
                f"Replaced weak `hashlib.{algo}` password hashing on `{var_name}` with salted "
                "`hashlib.pbkdf2_hmac('sha256', ..., os.urandom(16), 260_000)` (CWE-327 / CWE-328). "
                "Store the returned `salt:hash` string and compare using `hmac.compare_digest` during verification."
            )
        else:
            new_line = f"{indent}{var_name} = hashlib.sha256({data_expr.strip()}).hexdigest(){comment_suffix}\n"
            new_lines = lines[:idx] + [new_line] + lines[idx + 1 :]
            explanation = (
                f"Replaced deprecated `hashlib.{algo}` digest with `hashlib.sha256` to avoid collision vulnerabilities (CWE-327)."
            )
    else:
        match = re.search(r"\bhashlib\.(md5|sha1)\s*\(", line)
        if not match:
            return None
        algo = match.group(1)
        new_line = re.sub(r"\bhashlib\.(md5|sha1)\s*\(", "hashlib.sha256(", line, count=1)
        new_lines = lines[:idx] + [new_line] + lines[idx + 1 :]
        explanation = (
            f"Replaced deprecated `hashlib.{algo}(...)` call with `hashlib.sha256(...)` to eliminate weak cryptographic hashing (CWE-327)."
        )

    patched = "".join(new_lines)
    scope_check = (
        f"    target = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == {fn_name!r})\n"
        if fn_name
        else "    target = tree\n"
    )
    test_code = (
        "import ast\n"
        "from pathlib import Path\n\n"
        f"def test_no_weak_hash_{suffix}():\n"
        f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
        "    tree = ast.parse(src)\n"
        f"{scope_check}"
        "    weak = [\n"
        "        n for n in ast.walk(target)\n"
        "        if isinstance(n, ast.Call)\n"
        "        and isinstance(n.func, ast.Attribute)\n"
        "        and isinstance(n.func.value, ast.Name)\n"
        "        and n.func.value.id == 'hashlib'\n"
        "        and n.func.attr in {'md5', 'sha1'}\n"
        "    ]\n"
        "    assert weak == [], 'Weak hash algorithms (md5/sha1) must not be used'\n"
    )
    return _finalize_candidate(
        file_path=file_path,
        source=source,
        patched=patched,
        explanation=explanation,
        generated_test_code=test_code,
    )


def _fix_open_without_context_manager(
    file_path: str, source: str, finding: Finding
) -> ProposedFixCandidate | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    lines = source.splitlines(keepends=True)
    block_info = _find_block_containing_line(tree, finding.start_line)
    if block_info is None:
        return None
    stmts, stmt_idx = block_info
    stmt = stmts[stmt_idx]

    if not (
        isinstance(stmt, ast.Assign)
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
        and isinstance(stmt.value, ast.Call)
        and isinstance(stmt.value.func, ast.Name)
        and stmt.value.func.id == "open"
        and stmt.lineno == getattr(stmt, "end_lineno", stmt.lineno)
    ):
        return None

    handle_var = stmt.targets[0].id
    # Do not wrap if the handle itself is returned from the block
    for later in stmts[stmt_idx + 1 :]:
        if isinstance(later, ast.Return) and isinstance(later.value, ast.Name) and later.value.id == handle_var:
            return None

    # Find last statement in the same block referencing handle_var (before returning another value)
    last_use_idx = stmt_idx
    for j in range(stmt_idx + 1, len(stmts)):
        later = stmts[j]
        refs = any(isinstance(n, ast.Name) and n.id == handle_var for n in ast.walk(later))
        if refs:
            if isinstance(later, ast.Return):
                # Allow wrapping `return file.read()` itself
                last_use_idx = j
                break
            last_use_idx = j
        if isinstance(later, ast.Return):
            break

    if last_use_idx == stmt_idx:
        return None

    open_idx = stmt.lineno - 1
    end_stmt = stmts[last_use_idx]
    end_line_idx = (getattr(end_stmt, "end_lineno", end_stmt.lineno) or end_stmt.lineno) - 1
    indent_match = re.match(r"^(\s*)", lines[open_idx])
    base_indent = indent_match.group(1) if indent_match else ""
    open_expr = ast.unparse(stmt.value)

    # Identify standalone `<handle_var>.close()` statements to drop inside the `with` block
    close_lines: set[int] = set()
    for later in stmts[stmt_idx + 1 : last_use_idx + 1]:
        if (
            isinstance(later, ast.Expr)
            and isinstance(later.value, ast.Call)
            and isinstance(later.value.func, ast.Attribute)
            and isinstance(later.value.func.value, ast.Name)
            and later.value.func.value.id == handle_var
            and later.value.func.attr == "close"
        ):
            for ln in range(later.lineno - 1, (getattr(later, "end_lineno", later.lineno) or later.lineno)):
                close_lines.add(ln)

    body_lines: list[str] = []
    for ln_idx in range(open_idx + 1, end_line_idx + 1):
        if ln_idx in close_lines:
            continue
        raw = lines[ln_idx]
        body_lines.append(("    " + raw) if raw.strip() else raw)

    with_header = f"{base_indent}with {open_expr} as {handle_var}:\n"
    new_lines = lines[:open_idx] + [with_header] + body_lines + lines[end_line_idx + 1 :]
    patched = "".join(new_lines)

    fn = _find_enclosing_function(source, finding.start_line)
    fn_name = fn.name if fn else None
    suffix = _safe_test_suffix(finding.code)
    scope_check = (
        f"    target = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == {fn_name!r})\n"
        if fn_name
        else "    target = tree\n"
    )
    test_code = (
        "import ast\n"
        "from pathlib import Path\n\n"
        f"def test_open_uses_context_manager_{suffix}():\n"
        f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
        "    tree = ast.parse(src)\n"
        f"{scope_check}"
        "    bare_opens = [\n"
        "        n for n in ast.walk(target)\n"
        "        if isinstance(n, ast.Assign)\n"
        "        and isinstance(n.value, ast.Call)\n"
        "        and isinstance(n.value.func, ast.Name)\n"
        "        and n.value.func.id == 'open'\n"
        "    ]\n"
        "    assert bare_opens == [], 'open() must be used inside a with context manager so files are closed'\n"
    )
    return _finalize_candidate(
        file_path=file_path,
        source=source,
        patched=patched,
        explanation=(
            f"Wrapped `{handle_var} = {open_expr}` in a `with {open_expr} as {handle_var}:` context manager "
            "so the file descriptor is always closed automatically, even if an exception is raised."
        ),
        generated_test_code=test_code,
    )


def _fix_unnecessary_open_mode(
    file_path: str, source: str, finding: Finding
) -> ProposedFixCandidate | None:
    lines = source.splitlines(keepends=True)
    idx = finding.start_line - 1
    if not (0 <= idx < len(lines)):
        return None
    line = lines[idx]
    pattern = r'(\bopen\s*\([^,\)\n]+)\s*,\s*(?:mode\s*=\s*)?(["\'])rt?\2(\s*[,\)])'
    new_line, count = re.subn(pattern, r"\1\3", line, count=1)
    if count == 0 or new_line == line:
        return None
    patched = "".join(lines[:idx] + [new_line] + lines[idx + 1 :])

    fn = _find_enclosing_function(source, finding.start_line)
    fn_name = fn.name if fn else None
    suffix = _safe_test_suffix(finding.code)
    scope_check = (
        f"    target = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == {fn_name!r})\n"
        if fn_name
        else "    target = tree\n"
    )
    test_code = (
        "import ast\n"
        "from pathlib import Path\n\n"
        f"def test_no_redundant_open_mode_{suffix}():\n"
        f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
        "    tree = ast.parse(src)\n"
        f"{scope_check}"
        "    redundant = []\n"
        "    for n in ast.walk(target):\n"
        "        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'open':\n"
        "            if len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) and n.args[1].value in {'r', 'rt'}:\n"
        "                redundant.append(n.lineno)\n"
        "            for kw in n.keywords:\n"
        "                if kw.arg == 'mode' and isinstance(kw.value, ast.Constant) and kw.value.value in {'r', 'rt'}:\n"
        "                    redundant.append(n.lineno)\n"
        "    assert redundant == [], 'Redundant read mode argument should be omitted from open()'\n"
    )
    return _finalize_candidate(
        file_path=file_path,
        source=source,
        patched=patched,
        explanation="Removed redundant default read mode argument (`\"r\"`) from `open(...)` call (UP015).",
        generated_test_code=test_code,
    )


def _fix_return_condition_directly(
    file_path: str, source: str, finding: Finding
) -> ProposedFixCandidate | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    block_info = _find_block_containing_line(tree, finding.start_line)
    if block_info is None:
        return None
    stmts, stmt_idx = block_info
    stmt = stmts[stmt_idx]
    if not isinstance(stmt, ast.If):
        return None
    if len(stmt.body) != 1 or not isinstance(stmt.body[0], ast.Return):
        return None
    if not (isinstance(stmt.body[0].value, ast.Constant) and isinstance(stmt.body[0].value.value, bool)):
        return None
    if_ret_bool = stmt.body[0].value.value

    replace_end_stmt: ast.stmt | None = None
    else_ret_bool: bool | None = None
    if len(stmt.orelse) == 1 and isinstance(stmt.orelse[0], ast.Return):
        ev = stmt.orelse[0].value
        if isinstance(ev, ast.Constant) and isinstance(ev.value, bool):
            else_ret_bool = ev.value
            replace_end_stmt = stmt
    elif not stmt.orelse and stmt_idx + 1 < len(stmts) and isinstance(stmts[stmt_idx + 1], ast.Return):
        ev = stmts[stmt_idx + 1].value
        if isinstance(ev, ast.Constant) and isinstance(ev.value, bool):
            else_ret_bool = ev.value
            replace_end_stmt = stmts[stmt_idx + 1]

    if replace_end_stmt is None or else_ret_bool is None or if_ret_bool == else_ret_bool:
        return None

    cond_src = ast.unparse(stmt.test)
    if if_ret_bool is True:
        ret_expr = cond_src if isinstance(stmt.test, (ast.Compare, ast.UnaryOp, ast.BoolOp)) else f"bool({cond_src})"
    else:
        ret_expr = f"not ({cond_src})"

    lines = source.splitlines(keepends=True)
    start_idx = stmt.lineno - 1
    end_idx = (getattr(replace_end_stmt, "end_lineno", replace_end_stmt.lineno) or replace_end_stmt.lineno) - 1
    indent_match = re.match(r"^(\s*)", lines[start_idx])
    indent = indent_match.group(1) if indent_match else ""
    new_lines = lines[:start_idx] + [f"{indent}return {ret_expr}\n"] + lines[end_idx + 1 :]
    patched = "".join(new_lines)

    fn = _find_enclosing_function(source, finding.start_line)
    fn_name = fn.name if fn else None
    suffix = _safe_test_suffix(finding.code)
    scope_check = (
        f"    target = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == {fn_name!r})\n"
        if fn_name
        else "    target = tree\n"
    )
    test_code = (
        "import ast\n"
        "from pathlib import Path\n\n"
        f"def test_direct_return_condition_{suffix}():\n"
        f"    src = Path({file_path!r}).read_text(encoding='utf-8')\n"
        "    tree = ast.parse(src)\n"
        f"{scope_check}"
        "    redundant_ifs = []\n"
        "    for n in ast.walk(target):\n"
        "        if isinstance(n, ast.If) and len(n.body) == 1 and isinstance(n.body[0], ast.Return):\n"
        "            if isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, bool):\n"
        "                redundant_ifs.append(n.lineno)\n"
        "    assert redundant_ifs == [], 'Return boolean condition directly instead of if/return True/False'\n"
    )
    auth_note = ""
    if any(tok in cond_src.lower() or (fn_name and tok in fn_name.lower()) for tok in ("role", "admin", "auth", "perm")):
        auth_note = (
            " Note: behavior was preserved verbatim; manually verify whether the authorization "
            f"condition `{cond_src}` matches your intended access policy."
        )
    return _finalize_candidate(
        file_path=file_path,
        source=source,
        patched=patched,
        explanation=f"Simplified redundant `if ...: return {if_ret_bool}` branch to `return {ret_expr}` (SIM103).{auth_note}",
        generated_test_code=test_code,
    )


def _try_llm_fix_synthesis(
    *,
    router: ModelRouter,
    file_path: str,
    source: str,
    finding: Finding,
) -> ProposedFixCandidate | None:
    if not router.is_llm_active:
        return None

    nonce, wrapped = wrap_untrusted_code({file_path: source})
    system_prompt = build_hardened_system_prompt(
        "You are the Sentinel AI Fix Assistant. Propose a minimal, safe fix for the verified finding. "
        "Return JSON: {\"patched_file_content\": \"...\", \"explanation\": \"...\", \"pytest_code\": \"...\"}.",
        nonce,
    )
    user_prompt = (
        f"Finding: [{finding.severity.value}] {finding.title} at {file_path}:{finding.start_line}\n"
        f"Description: {finding.description}\n\n"
        f"{wrapped}"
    )
    resp = router.invoke_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        tier="reasoning",
        max_tokens=1600,
    )
    parsed = resp.parsed_json or {}
    patched_content = parsed.get("patched_file_content")
    explanation = parsed.get("explanation")
    if not isinstance(patched_content, str) or not isinstance(explanation, str):
        return None

    try:
        ast.parse(patched_content, filename=file_path)
    except SyntaxError:
        return None

    diff = generate_unified_diff(file_path, source, patched_content)
    if not diff:
        return None
    # Verify diff round-trips cleanly
    try:
        file_diffs = parse_file_diffs(diff)
        first_diff = next(iter(file_diffs.values()))
        apply_single_file_diff(source, first_diff)
    except PatchApplyError:
        return None

    test_code = parsed.get("pytest_code") if isinstance(parsed.get("pytest_code"), str) else None
    return ProposedFixCandidate(
        diff_patch=diff,
        explanation=explanation.strip(),
        generated_test_code=test_code,
        target_file=file_path,
    )


def generate_fix_for_finding(
    *,
    finding: Finding,
    project_dir: Path,
    router: ModelRouter | None = None,
) -> ProposedFixCandidate | None:
    """Synthesize a validated unified diff and pytest verification case without modifying project_dir."""
    target = (project_dir.resolve() / finding.file_path).resolve()
    if not target.is_relative_to(project_dir.resolve()) or not target.is_file():
        return None

    source = target.read_text(encoding="utf-8", errors="replace")

    # Match deterministic AST-safe fix templates first
    title_low = finding.title.lower()
    cat = finding.category.lower()

    if "bare except" in title_low or finding.engine_name == "code_parser" and "bare except" in title_low:
        res = _fix_bare_except(finding.file_path, source, finding)
        if res:
            return res
    if "mutable default" in title_low:
        res = _fix_mutable_default(finding.file_path, source, finding)
        if res:
            return res
    if "shell=true" in title_low or "shell equals true" in title_low or "b602" in title_low or "s602" in title_low:
        res = _fix_subprocess_shell_true(finding.file_path, source, finding)
        if res:
            return res
    if "eval(" in title_low or "b307" in title_low or "s307" in title_low:
        res = _fix_unsafe_eval(finding.file_path, source, finding)
        if res:
            return res
    if (
        cat == "secret_exposure"
        or "hardcoded credential" in title_low
        or "hardcoded password" in title_low
        or any(code in title_low for code in ("b105", "b106", "b107", "s105", "s106", "s107"))
    ):
        res = _fix_hardcoded_secret(finding.file_path, source, finding)
        if res:
            return res
    if "blocking call" in title_low and "time.sleep" in title_low:
        res = _fix_blocking_async(finding.file_path, source, finding)
        if res:
            return res
    if "sql injection" in title_low or "s608" in title_low or "b608" in title_low:
        res = _fix_sql_injection(finding.file_path, source, finding)
        if res:
            return res
    if any(tok in title_low for tok in ("b324", "s324", "b303", "s303", "md5", "sha1", "weak hash", "insecure hash")):
        res = _fix_weak_hash(finding.file_path, source, finding)
        if res:
            return res
    if "sim115" in title_low or "context manager for opening files" in title_low:
        res = _fix_open_without_context_manager(finding.file_path, source, finding)
        if res:
            return res
    if "up015" in title_low or "unnecessary mode argument" in title_low:
        res = _fix_unnecessary_open_mode(finding.file_path, source, finding)
        if res:
            return res
    if "sim103" in title_low or "return the condition" in title_low:
        res = _fix_return_condition_directly(finding.file_path, source, finding)
        if res:
            return res

    # Fallback to LLM Fix Assistant if configured
    model_router = router or ModelRouter()
    return _try_llm_fix_synthesis(
        router=model_router,
        file_path=finding.file_path,
        source=source,
        finding=finding,
    )
