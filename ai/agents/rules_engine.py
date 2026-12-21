"""Evaluation and prompt integration for organization/repository ReviewRule and Learning records."""

import ast
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ai.agents.schemas import ActiveLearning, ActiveReviewRule, CandidateFinding
from backend.core.logging import get_logger
from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from backend.findings.service import _SEVERITY_RANK, MergedFinding, compute_quality_score
from engines.security_analysis.semgrep_runner import _semgrep_env
from engines.signals import RawSignal, extract_code_snippet

logger = get_logger(__name__)

_SEMGREP_SEV = {
    "ERROR": Severity.HIGH,
    "WARNING": Severity.MEDIUM,
    "INFO": Severity.LOW,
}


def compute_rule_set_hash(
    active_rules: list[ActiveReviewRule],
    active_learnings: list[ActiveLearning],
) -> str:
    """Compute a deterministic hash over active rules and learnings for cache invalidation."""
    if not active_rules and not active_learnings:
        return "default"
    canonical = {
        "rules": [r.model_dump(mode="json") for r in sorted(active_rules, key=lambda x: x.id)],
        "learnings": [
            lr.model_dump(mode="json") for lr in sorted(active_learnings, key=lambda x: x.id)
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _dotted_call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted_call_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _parse_severity(value: Any, default: Severity = Severity.MEDIUM) -> Severity:
    if isinstance(value, Severity):
        return value
    if isinstance(value, str):
        val = value.strip().lower()
        for sev in Severity:
            if sev.value == val:
                return sev
    return default


def _eval_regex_rule(
    *,
    rule: ActiveReviewRule,
    pattern_str: str,
    files_map: dict[str, str],
    project_root: Path,
    category: str,
    evidence_source: EvidenceSourceType,
) -> list[RawSignal]:
    try:
        compiled = re.compile(pattern_str)
    except re.error as exc:
        logger.warning(
            "Invalid regex in ReviewRule",
            extra={"extra_data": {"rule_id": rule.id, "error": str(exc)}},
        )
        return []

    sev = rule.severity_override or _parse_severity(rule.rule_payload.get("severity"), Severity.MEDIUM)
    signals: list[RawSignal] = []
    for rel_path, content in sorted(files_map.items()):
        for idx, line in enumerate(content.splitlines(), start=1):
            if compiled.search(line):
                signals.append(
                    RawSignal(
                        engine_name="custom_rule",
                        rule_id=f"RULE-{rule.id[:8]}",
                        category=category,
                        title=f"Custom rule '{rule.name}' violated",
                        severity=sev,
                        confidence=0.9,
                        file_path=rel_path,
                        start_line=idx,
                        end_line=idx,
                        description=rule.description,
                        impact=f"Violates organization/repository rule '{rule.name}'.",
                        evidence_source=evidence_source,
                        evidence_summary=f"Rule '{rule.name}' pattern matched at {rel_path}:{idx}",
                        code_snippet=extract_code_snippet(project_root / rel_path, idx, idx),
                        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                        metadata={"custom_rule_id": rule.id, "custom_rule_name": rule.name},
                    )
                )
    return signals


def _eval_ast_policy_rule(
    *,
    rule: ActiveReviewRule,
    files_map: dict[str, str],
    project_root: Path,
) -> list[RawSignal]:
    payload = rule.rule_payload or {}
    sev = rule.severity_override or _parse_severity(payload.get("severity"), Severity.HIGH)
    forbidden_calls = {str(c).strip() for c in (payload.get("forbidden_calls") or []) if str(c).strip()}
    forbidden_imports = {str(m).strip() for m in (payload.get("forbidden_imports") or []) if str(m).strip()}
    max_func_lines = payload.get("max_function_lines")
    category = str(payload.get("category") or "bug_risk")

    signals: list[RawSignal] = []

    if payload.get("pattern") or payload.get("regex"):
        pat = str(payload.get("pattern") or payload.get("regex"))
        signals.extend(
            _eval_regex_rule(
                rule=rule,
                pattern_str=pat,
                files_map=files_map,
                project_root=project_root,
                category=category,
                evidence_source=EvidenceSourceType.AST,
            )
        )

    if not forbidden_calls and not forbidden_imports and max_func_lines is None:
        return signals

    for rel_path, content in sorted(files_map.items()):
        try:
            tree = ast.parse(content, filename=rel_path)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if forbidden_calls and isinstance(node, ast.Call):
                call_name = _dotted_call_name(node.func)
                if call_name in forbidden_calls or any(
                    call_name.endswith(f".{fc}") for fc in forbidden_calls
                ):
                    line_no = max(1, int(getattr(node, "lineno", 1)))
                    signals.append(
                        RawSignal(
                            engine_name="custom_ast_policy",
                            rule_id=f"ASTPOL-{rule.id[:8]}",
                            category=category,
                            title=f"{rule.name}: forbidden call '{call_name}'",
                            severity=sev,
                            confidence=0.95,
                            file_path=rel_path,
                            start_line=line_no,
                            end_line=max(line_no, int(getattr(node, "end_lineno", line_no) or line_no)),
                            description=rule.description,
                            impact=f"Call to '{call_name}' violates AST policy '{rule.name}'.",
                            evidence_source=EvidenceSourceType.AST,
                            evidence_summary=f"AST policy '{rule.name}' detected call '{call_name}' at {rel_path}:{line_no}",
                            code_snippet=extract_code_snippet(project_root / rel_path, line_no, line_no),
                            verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                            metadata={"custom_rule_id": rule.id, "custom_rule_name": rule.name},
                        )
                    )

            if forbidden_imports and isinstance(node, (ast.Import, ast.ImportFrom)):
                imported_names: list[str] = []
                if isinstance(node, ast.Import):
                    imported_names = [alias.name for alias in node.names]
                elif node.module:
                    imported_names = [node.module]
                matched = [
                    name
                    for name in imported_names
                    if name in forbidden_imports
                    or any(name.startswith(f"{fi}.") for fi in forbidden_imports)
                ]
                if matched:
                    line_no = max(1, int(getattr(node, "lineno", 1)))
                    signals.append(
                        RawSignal(
                            engine_name="custom_ast_policy",
                            rule_id=f"ASTPOL-{rule.id[:8]}",
                            category=category,
                            title=f"{rule.name}: forbidden import '{matched[0]}'",
                            severity=sev,
                            confidence=0.95,
                            file_path=rel_path,
                            start_line=line_no,
                            end_line=line_no,
                            description=rule.description,
                            impact=f"Import of '{matched[0]}' violates AST policy '{rule.name}'.",
                            evidence_source=EvidenceSourceType.AST,
                            evidence_summary=f"AST policy '{rule.name}' detected import '{matched[0]}' at {rel_path}:{line_no}",
                            code_snippet=extract_code_snippet(project_root / rel_path, line_no, line_no),
                            verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                            metadata={"custom_rule_id": rule.id, "custom_rule_name": rule.name},
                        )
                    )

            if max_func_lines is not None and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start_ln = max(1, int(getattr(node, "lineno", 1)))
                end_ln = max(start_ln, int(getattr(node, "end_lineno", start_ln) or start_ln))
                fn_len = end_ln - start_ln + 1
                if fn_len > int(max_func_lines):
                    signals.append(
                        RawSignal(
                            engine_name="custom_ast_policy",
                            rule_id=f"ASTPOL-{rule.id[:8]}",
                            category="code_quality",
                            title=f"{rule.name}: function '{node.name}' exceeds {max_func_lines} lines ({fn_len})",
                            severity=rule.severity_override or _parse_severity(payload.get("severity"), Severity.MEDIUM),
                            confidence=0.95,
                            file_path=rel_path,
                            start_line=start_ln,
                            end_line=end_ln,
                            description=rule.description,
                            impact=f"Function length ({fn_len} lines) exceeds policy limit ({max_func_lines}).",
                            evidence_source=EvidenceSourceType.AST,
                            evidence_summary=f"AST policy '{rule.name}' measured {fn_len} lines in '{node.name}'",
                            code_snippet=extract_code_snippet(project_root / rel_path, start_ln, start_ln),
                            verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                            metadata={"custom_rule_id": rule.id, "custom_rule_name": rule.name},
                        )
                    )
    return signals


def _eval_semgrep_yaml_rule(
    *,
    rule: ActiveReviewRule,
    files_map: dict[str, str],
    project_root: Path,
) -> list[RawSignal]:
    payload = rule.rule_payload or {}
    yaml_text = payload.get("yaml")
    semgrep_bin = shutil.which("semgrep")
    if semgrep_bin and isinstance(yaml_text, str) and yaml_text.strip():
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".yml", encoding="utf-8", delete=True
            ) as tmp_cfg:
                tmp_cfg.write(yaml_text)
                tmp_cfg.flush()
                proc = subprocess.run(
                    [
                        semgrep_bin,
                        "--config",
                        tmp_cfg.name,
                        "--json",
                        "--quiet",
                        "--metrics=off",
                        "--disable-version-check",
                        "--no-git-ignore",
                        ".",
                    ],
                    cwd=str(project_root),
                    env=_semgrep_env(),
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
            if proc.stdout.strip():
                data = json.loads(proc.stdout)
                signals: list[RawSignal] = []
                for res in data.get("results", []):
                    rel_path = Path(str(res.get("path") or "")).as_posix().lstrip("./")
                    start_line = max(1, int((res.get("start") or {}).get("line") or 1))
                    end_line = max(start_line, int((res.get("end") or {}).get("line") or start_line))
                    extra = res.get("extra") or {}
                    sev = rule.severity_override or _SEMGREP_SEV.get(
                        str(extra.get("severity", "WARNING")).upper(),
                        Severity.MEDIUM,
                    )
                    signals.append(
                        RawSignal(
                            engine_name="custom_semgrep",
                            rule_id=f"SEMGREP-{res.get('check_id', rule.id[:8])}",
                            category="security",
                            title=str(extra.get("message") or rule.name)[:200],
                            severity=sev,
                            confidence=0.9,
                            file_path=rel_path,
                            start_line=start_line,
                            end_line=end_line,
                            description=str(extra.get("message") or rule.description),
                            impact=f"Matched custom Semgrep rule '{rule.name}'.",
                            evidence_source=EvidenceSourceType.SEMGREP,
                            evidence_summary=f"Custom Semgrep rule '{rule.name}' matched at {rel_path}:{start_line}",
                            code_snippet=extract_code_snippet(project_root / rel_path, start_line, end_line),
                            verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                            metadata={"custom_rule_id": rule.id, "custom_rule_name": rule.name},
                        )
                    )
                return signals
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            logger.warning(
                "Custom Semgrep rule execution failed",
                extra={"extra_data": {"rule_id": rule.id, "error": str(exc)}},
            )

    if payload.get("pattern") or payload.get("regex"):
        return _eval_regex_rule(
            rule=rule,
            pattern_str=str(payload.get("pattern") or payload.get("regex")),
            files_map=files_map,
            project_root=project_root,
            category=str(payload.get("category") or "security"),
            evidence_source=EvidenceSourceType.SEMGREP,
        )
    return []


def evaluate_deterministic_rules(
    *,
    project_root: Path,
    files_map: dict[str, str],
    active_rules: list[ActiveReviewRule],
) -> list[RawSignal]:
    """Evaluate active AST_POLICY and SEMGREP_YAML ReviewRule records deterministically."""
    if not active_rules or not files_map:
        return []

    signals: list[RawSignal] = []
    for rule in active_rules:
        rtype = rule.rule_type.lower()
        if rtype == "ast_policy":
            signals.extend(
                _eval_ast_policy_rule(rule=rule, files_map=files_map, project_root=project_root)
            )
        elif rtype == "semgrep_yaml":
            signals.extend(
                _eval_semgrep_yaml_rule(rule=rule, files_map=files_map, project_root=project_root)
            )
    return signals


def _extract_learning_parts(pattern_summary: str) -> tuple[str, str]:
    """Extract (title_part, file_part) from '{engine}: {title} in {file_path}' if present."""
    title_part = pattern_summary
    file_part = ""
    if ": " in pattern_summary:
        title_part = pattern_summary.split(": ", 1)[1]
    if " in " in title_part:
        head, tail = title_part.rsplit(" in ", 1)
        title_part = head.strip()
        file_part = tail.strip()
    return title_part, file_part


def apply_learnings_to_candidates(
    *,
    candidates: list[CandidateFinding],
    active_learnings: list[ActiveLearning],
) -> tuple[list[CandidateFinding], list[dict[str, Any]], list[dict[str, Any]]]:
    """Filter candidate findings matched by active false-positive/wont-fix Learning records."""
    if not active_learnings:
        return candidates, [], []

    suppress_learnings = [
        lr
        for lr in active_learnings
        if (lr.feedback_action or "").lower() in {"false_positive", "wont_fix"}
    ]
    applied_records: list[dict[str, Any]] = [
        {
            "id": lr.id,
            "scope": lr.scope,
            "feedback_action": lr.feedback_action,
            "pattern_summary": lr.pattern_summary,
            "suppressed_count": 0,
        }
        for lr in active_learnings
    ]
    applied_by_id = {rec["id"]: rec for rec in applied_records}

    if not suppress_learnings:
        return candidates, [], applied_records

    kept: list[CandidateFinding] = []
    suppressed: list[dict[str, Any]] = []

    for cand in candidates:
        matched_lr: ActiveLearning | None = None
        cand_title_norm = cand.title.strip().lower()
        for lr in suppress_learnings:
            title_part, file_part = _extract_learning_parts(lr.pattern_summary)
            title_norm = title_part.strip().lower()
            title_matches = bool(title_norm) and (
                cand_title_norm == title_norm
                or title_norm in cand_title_norm
                or cand_title_norm in title_norm
            )
            if not title_matches:
                continue
            if lr.scope == "org" or not file_part or file_part == cand.file_path:
                matched_lr = lr
                break

        if matched_lr is not None:
            applied_by_id[matched_lr.id]["suppressed_count"] += 1
            suppressed.append(
                {
                    "title": cand.title,
                    "agent": cand.agent_name,
                    "file_path": cand.file_path,
                    "reason": (
                        f"Suppressed by active {matched_lr.scope} learning "
                        f"({matched_lr.feedback_action}): {matched_lr.rule_guidance}"
                    ),
                }
            )
        else:
            kept.append(cand)

    return kept, suppressed, applied_records


def apply_severity_overrides_and_quality_gates(
    *,
    findings: list[MergedFinding],
    file_count: int,
    active_rules: list[ActiveReviewRule],
) -> tuple[float, dict[str, Any]]:
    """Apply matching rule severity overrides and evaluate quality_gate ReviewRule thresholds."""
    for rule in active_rules:
        if rule.severity_override is None:
            continue
        payload = rule.rule_payload or {}
        target_category = str(payload.get("category") or "").strip().lower()
        target_rule_id = str(payload.get("rule_id") or "").strip().lower()
        if not target_category and not target_rule_id:
            continue
        for f in findings:
            cat_match = bool(target_category) and f.category.lower() == target_category
            ev_match = bool(target_rule_id) and any(
                str(ev.metadata_json.get("rule_id") or "").lower() == target_rule_id
                for ev in f.evidence_items
            )
            if cat_match or ev_match:
                f.severity = rule.severity_override

    quality_score = compute_quality_score(findings, file_count)

    violations: list[dict[str, Any]] = []
    evaluated_gates: list[str] = []
    for rule in active_rules:
        if rule.rule_type.lower() != "quality_gate":
            continue
        evaluated_gates.append(rule.name)
        payload = rule.rule_payload or {}

        block_sev_raw = payload.get("block_severity")
        if block_sev_raw:
            threshold = _parse_severity(block_sev_raw, Severity.HIGH)
            blocking = [
                f for f in findings if _SEVERITY_RANK[f.severity] >= _SEVERITY_RANK[threshold]
            ]
            if blocking:
                violations.append(
                    {
                        "rule_id": rule.id,
                        "rule_name": rule.name,
                        "condition": f"block_severity>={threshold.value}",
                        "matching_findings": len(blocking),
                    }
                )

        min_score = payload.get("min_quality_score")
        if min_score is not None and quality_score < float(min_score):
            violations.append(
                {
                    "rule_id": rule.id,
                    "rule_name": rule.name,
                    "condition": f"min_quality_score>={min_score}",
                    "actual_quality_score": quality_score,
                }
            )

        max_findings = payload.get("max_findings")
        if max_findings is not None and len(findings) > int(max_findings):
            violations.append(
                {
                    "rule_id": rule.id,
                    "rule_name": rule.name,
                    "condition": f"max_findings<={max_findings}",
                    "actual_findings": len(findings),
                }
            )

    gate_report = {
        "passed": len(violations) == 0,
        "evaluated_gates": evaluated_gates,
        "violations": violations,
    }
    return quality_score, gate_report


def build_rules_and_learnings_prompt_context(
    *,
    active_rules: list[ActiveReviewRule],
    active_learnings: list[ActiveLearning],
) -> str:
    """Format active guidelines and team learnings for LLM specialist prompts."""
    lines: list[str] = []
    nl_rules = [
        r for r in active_rules if r.rule_type.lower() == "natural_language_guideline"
    ]
    if nl_rules:
        lines.append("ACTIVE CUSTOM REVIEW GUIDELINES:")
        for r in nl_rules[:15]:
            sev_note = f" [severity={r.severity_override.value}]" if r.severity_override else ""
            lines.append(f"- {r.name}{sev_note}: {r.description}")

    if active_learnings:
        lines.append("ACTIVE REPOSITORY/ORG LEARNINGS (prior team feedback):")
        for lr in active_learnings[:15]:
            action_tag = f"[{lr.feedback_action}] " if lr.feedback_action else ""
            lines.append(f"- {action_tag}{lr.pattern_summary} -> Guidance: {lr.rule_guidance}")

    return "\n".join(lines)
