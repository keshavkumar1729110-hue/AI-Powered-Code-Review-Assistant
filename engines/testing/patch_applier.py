"""Safe unified-diff generation, application, and AST validation utilities."""

import ast
import difflib
import re
from pathlib import Path

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class PatchApplyError(ValueError):
    """Raised when a unified diff cannot be safely or cleanly applied."""


def generate_unified_diff(file_path: str, original_source: str, patched_source: str) -> str:
    """Produce a standard unified diff for a single file."""
    orig_lines = original_source.splitlines(keepends=True)
    new_lines = patched_source.splitlines(keepends=True)
    diff_lines = list(
        difflib.unified_diff(
            orig_lines,
            new_lines,
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
            n=3,
        )
    )
    return "".join(diff_lines)


def _normalize_diff_target(raw_path: str) -> str:
    cleaned = raw_path.strip().split("\t")[0]
    if cleaned.startswith(("a/", "b/")):
        cleaned = cleaned[2:]
    normalized = cleaned.replace("\\", "/").strip("/")
    if not normalized or normalized.startswith("/") or ":" in normalized:
        raise PatchApplyError(f"Unsafe target path in diff header: '{raw_path}'.")
    parts = [p for p in normalized.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        raise PatchApplyError(f"Path traversal rejected in diff header: '{raw_path}'.")
    return "/".join(parts)


def parse_file_diffs(diff_patch: str) -> dict[str, list[str]]:
    """Split a unified diff into per-file diff line lists."""
    lines = diff_patch.splitlines(keepends=True)
    files: dict[str, list[str]] = {}
    current_path: str | None = None
    i = 0

    while i < len(lines):
        line = lines[i]
        if line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            target_raw = lines[i + 1][4:].strip()
            current_path = _normalize_diff_target(target_raw)
            files.setdefault(current_path, []).extend([line, lines[i + 1]])
            i += 2
            continue
        if current_path is not None:
            files[current_path].append(line)
        i += 1

    if not files:
        raise PatchApplyError("Diff contains no valid file headers (--- / +++).")
    return files


def apply_single_file_diff(original_source: str, file_diff_lines: list[str]) -> str:
    """Apply unified diff hunks for one file strictly verifying context and removed lines."""
    orig_lines = original_source.splitlines(keepends=True)
    had_trailing_nl = original_source.endswith("\n")
    out_lines: list[str] = []
    orig_idx = 0
    i = 0

    # Skip file headers until first hunk
    while i < len(file_diff_lines) and not file_diff_lines[i].startswith("@@ "):
        i += 1

    if i >= len(file_diff_lines):
        raise PatchApplyError("No hunk headers (@@) found in unified diff.")

    while i < len(file_diff_lines):
        header = file_diff_lines[i]
        match = _HUNK_HEADER_RE.match(header)
        if not match:
            raise PatchApplyError(f"Invalid hunk header: {header.strip()}")

        old_start = int(match.group(1))
        # old_start is 1-based unless empty file (0)
        target_idx = max(0, old_start - 1)
        if target_idx < orig_idx or target_idx > len(orig_lines):
            raise PatchApplyError(f"Hunk start line {old_start} out of bounds.")

        out_lines.extend(orig_lines[orig_idx:target_idx])
        orig_idx = target_idx
        i += 1

        while i < len(file_diff_lines) and not file_diff_lines[i].startswith("@@ "):
            hline = file_diff_lines[i]
            if hline.startswith("\\"):
                i += 1
                continue
            if not hline:
                i += 1
                continue

            prefix = hline[0]
            content = hline[1:]
            if prefix == " ":
                if orig_idx >= len(orig_lines) or orig_lines[orig_idx].rstrip("\r\n") != content.rstrip("\r\n"):
                    raise PatchApplyError(
                        f"Context mismatch at line {orig_idx + 1}: expected {content.strip()!r}"
                    )
                out_lines.append(orig_lines[orig_idx])
                orig_idx += 1
            elif prefix == "-":
                if orig_idx >= len(orig_lines) or orig_lines[orig_idx].rstrip("\r\n") != content.rstrip("\r\n"):
                    raise PatchApplyError(
                        f"Removal mismatch at line {orig_idx + 1}: expected {content.strip()!r}"
                    )
                orig_idx += 1
            elif prefix == "+":
                line_to_add = content if content.endswith("\n") else content + ("\n" if had_trailing_nl else "")
                out_lines.append(line_to_add)
            else:
                raise PatchApplyError(f"Unexpected diff line prefix {prefix!r} in hunk.")
            i += 1

    out_lines.extend(orig_lines[orig_idx:])
    return "".join(out_lines)


def apply_patch_in_directory(work_dir: Path, diff_patch: str) -> list[Path]:
    """Apply a unified diff inside an isolated working directory and AST-validate Python files."""
    root = work_dir.resolve()
    file_diffs = parse_file_diffs(diff_patch)
    modified_files: list[Path] = []

    for rel_path, diff_lines in file_diffs.items():
        target = (root / rel_path).resolve()
        if not target.is_relative_to(root):
            raise PatchApplyError(f"Patched path escapes working directory: '{rel_path}'.")
        if not target.exists() or not target.is_file():
            raise PatchApplyError(f"Target file does not exist in snapshot: '{rel_path}'.")

        original_text = target.read_text(encoding="utf-8", errors="replace")
        patched_text = apply_single_file_diff(original_text, diff_lines)

        if target.suffix.lower() == ".py":
            try:
                ast.parse(patched_text, filename=rel_path)
            except SyntaxError as exc:
                raise PatchApplyError(
                    f"Patched '{rel_path}' failed Python AST syntax check: {exc.msg} (line {exc.lineno})."
                ) from exc

        target.write_text(patched_text, encoding="utf-8")
        modified_files.append(target)

    return modified_files
