"""Idempotent GitHub PR review summary & inline finding formatter/publisher."""

from typing import Any

from backend.db.models import Finding, Review, SuggestedFix
from engines.redaction import redact_secrets_in_text
from integrations.github.client import GitHubClient


def build_pr_summary_markdown(
    *,
    review: Review,
    repo_full_name: str,
    findings: list[Finding],
) -> str:
    marker = f"<!-- sentinel-ai-review:{review.id} -->"
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
    for f in findings:
        counts[f.severity.value] = counts.get(f.severity.value, 0) + 1

    lines = [
        marker,
        f"## Sentinel AI Code Review — `{repo_full_name}`",
        "",
        f"- **Quality Score:** `{review.quality_score if review.quality_score is not None else 'N/A'}/100`",
        (
            f"- **Findings:** {len(findings)} total "
            f"({counts['critical']} critical, {counts['high']} high, {counts['medium']} medium, "
            f"{counts['low']} low, {counts['info']} info)"
        ),
        "",
    ]
    if findings:
        lines.append("### Prioritized Findings")
        for f in findings[:10]:
            lines.append(
                f"- **{f.code}** [`{f.severity.value.upper()}` · {int(f.confidence * 100)}% conf · "
                f"`{f.verification_status.value}`] `{f.file_path}:{f.start_line}` — {redact_secrets_in_text(f.title)}"
            )
    else:
        lines.append("No issues detected in analyzed Python files.")
    return "\n".join(lines)


def build_inline_comment_body(finding: Finding, fix: SuggestedFix | None = None) -> str:
    marker = f"<!-- sentinel-finding:{finding.fingerprint_hash[:16]} -->"
    parts = [
        marker,
        f"**[{finding.severity.value.upper()}] {finding.code}: {redact_secrets_in_text(finding.title)}**",
        f"Confidence: `{int(finding.confidence * 100)}%` | Verification: `{finding.verification_status.value}`",
        "",
        redact_secrets_in_text(finding.description),
        "",
        f"**Impact:** {finding.impact}",
    ]
    if finding.cwe_id:
        parts.append(f"**Security:** `{finding.cwe_id}` ({finding.owasp_category or 'OWASP'})")
    if fix is not None:
        parts.extend(
            [
                "",
                "**Suggested Fix (requires developer approval):**",
                "```diff",
                redact_secrets_in_text(fix.diff_patch.strip()),
                "```",
            ]
        )
    return "\n".join(parts)


def publish_pr_review_to_github(
    *,
    client: GitHubClient,
    repo_full_name: str,
    pr_number: int,
    head_sha: str,
    review: Review,
    findings: list[Finding],
    fixes_by_finding_id: dict[str, SuggestedFix],
    changed_file_paths: set[str],
) -> dict[str, Any]:
    """Idempotently publish PR summary & inline findings without duplicating prior posts."""
    existing_comments = client.list_issue_comments(
        repo_full_name=repo_full_name,
        pr_number=pr_number,
    )
    existing_bodies = "\n".join(str(c.get("body") or "") for c in existing_comments)

    summary_marker = f"<!-- sentinel-ai-review:{review.id} -->"
    summary_posted = False
    if summary_marker not in existing_bodies:
        summary_md = build_pr_summary_markdown(
            review=review,
            repo_full_name=repo_full_name,
            findings=findings,
        )
        client.post_issue_comment(
            repo_full_name=repo_full_name,
            pr_number=pr_number,
            body=summary_md,
        )
        summary_posted = True

    inline_comments: list[dict[str, Any]] = []
    skipped_duplicates = 0
    for f in findings:
        if changed_file_paths and f.file_path not in changed_file_paths:
            continue
        fp_marker = f"<!-- sentinel-finding:{f.fingerprint_hash[:16]} -->"
        if fp_marker in existing_bodies:
            skipped_duplicates += 1
            continue
        inline_comments.append(
            {
                "path": f.file_path,
                "line": max(1, f.start_line),
                "body": build_inline_comment_body(f, fixes_by_finding_id.get(str(f.id))),
            }
        )

    inline_published = 0
    if inline_comments:
        client.create_pull_review(
            repo_full_name=repo_full_name,
            pr_number=pr_number,
            commit_id=head_sha,
            body="Sentinel AI inline findings (evidence-supported).",
            comments=inline_comments,
        )
        inline_published = len(inline_comments)

    return {
        "summary_posted": summary_posted,
        "inline_published": inline_published,
        "skipped_duplicates": skipped_duplicates,
    }
