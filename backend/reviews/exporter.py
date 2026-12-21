"""Export review reports as structured JSON or Markdown."""

from typing import Any


def render_review_markdown(review_payload: dict[str, Any]) -> str:
    """Render a review and its evidence-backed findings as a clean Markdown report."""
    lines: list[str] = [
        f"# Sentinel AI Code Review Report — `{review_payload['repository_name']}`",
        "",
        f"- **Review ID:** `{review_payload['id']}`",
        f"- **Status:** `{review_payload['status']}`",
        f"- **Quality Score:** {review_payload.get('quality_score', 'N/A')} / 100",
        f"- **Processing Time:** {review_payload.get('latency_ms', 'N/A')} ms",
        f"- **Files Analyzed:** {len(review_payload.get('changed_files', []))}",
        f"- **Total Findings:** {len(review_payload.get('findings', []))}",
        f"- **Agents Executed:** {', '.join(review_payload.get('agents_executed', [])) or 'N/A'}",
        "",
    ]

    ai_report = review_payload.get("ai_report") or {}
    if ai_report.get("executive_summary"):
        lines.extend(["## Executive Summary", "", ai_report["executive_summary"], ""])

    arch = review_payload.get("architecture_impact") or {}
    if arch.get("summary"):
        lines.extend(["## Architecture & Dependency Impact", "", arch["summary"], ""])

    lines.extend(["## Findings", ""])

    findings = review_payload.get("findings", [])
    if not findings:
        lines.append("No defects or security issues were detected.")
        return "\n".join(lines)

    for f in findings:
        lines.extend(
            [
                f"### {f['code']}: {f['title']}",
                f"- **Severity:** `{f['severity'].upper()}` | **Confidence:** `{int(f['confidence'] * 100)}%` | **Verification:** `{f['verification_status']}`",
                f"- **Category:** `{f['category']}` | **Engine:** `{f['engine']}`",
                f"- **Location:** `{f['file']}` (lines {f['start_line']}–{f['end_line']})",
            ]
        )
        if f.get("cwe_id") or f.get("owasp_category"):
            lines.append(
                f"- **Security Mapping:** {f.get('cwe_id') or '-'} / {f.get('owasp_category') or '-'}"
            )
        lines.extend(
            [
                "",
                f"**Explanation:** {f['description']}",
                "",
                f"**Impact:** {f['impact']}",
                "",
                "**Evidence:**",
            ]
        )
        for ev in f.get("evidence", []):
            lines.append(f"- `[{ev['source']}]` {ev['summary']}")
            if ev.get("code_snippet"):
                lines.extend(["```python", ev["code_snippet"], "```"])
        lines.append("")

    return "\n".join(lines)
