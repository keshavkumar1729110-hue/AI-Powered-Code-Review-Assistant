"""Multi-stage Python & AI review orchestrator (Stages 2–3)."""

import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ai.agents.pipeline import run_multi_agent_pipeline
from ai.agents.schemas import ActiveLearning, ActiveReviewRule
from ai.cache import AnalysisCache
from backend.core.logging import get_logger
from backend.db.models import (
    ChangedFile,
    ChangeType,
    Evidence,
    Feedback,
    Finding,
    FixVerificationStatus,
    Learning,
    LearningScope,
    Review,
    ReviewRule,
    ReviewStatus,
    SuggestedFix,
)
from engines.bug_detection.ruff_runner import run_ruff_analysis
from engines.code_parser.dependency_graph import build_dependency_graph
from engines.code_parser.python_ast import parse_python_project
from engines.code_parser.treesitter_parser import parse_with_treesitter
from engines.code_quality.complexity import run_code_quality_analysis
from engines.performance.static_perf import run_static_performance_analysis
from engines.security_analysis.bandit_runner import run_bandit_analysis
from engines.security_analysis.secret_scanner import scan_for_secrets
from engines.security_analysis.semgrep_runner import run_semgrep_analysis
from engines.testing.fix_generator import generate_fix_for_finding

logger = get_logger(__name__)
_ANALYSIS_CACHE = AnalysisCache()


def _load_active_rules_and_learnings(
    db: Session,
    *,
    organization_id: uuid.UUID,
    repository_id: uuid.UUID,
) -> tuple[list[ActiveReviewRule], list[ActiveLearning]]:
    rule_rows = (
        db.execute(
            select(ReviewRule)
            .where(
                ReviewRule.organization_id == organization_id,
                ReviewRule.is_enabled.is_(True),
                or_(
                    ReviewRule.repository_id.is_(None),
                    ReviewRule.repository_id == repository_id,
                ),
            )
            .order_by(ReviewRule.created_at.asc())
        )
        .scalars()
        .all()
    )
    active_rules = [
        ActiveReviewRule(
            id=str(r.id),
            name=r.name,
            description=r.description,
            rule_type=r.rule_type.value,
            rule_payload=r.rule_payload or {},
            severity_override=r.severity_override,
        )
        for r in rule_rows
    ]

    learning_rows = (
        db.execute(
            select(Learning, Feedback.action)
            .outerjoin(Feedback, Learning.source_feedback_id == Feedback.id)
            .where(
                Learning.organization_id == organization_id,
                Learning.is_active.is_(True),
                or_(
                    Learning.scope == LearningScope.ORG,
                    Learning.repository_id == repository_id,
                    Learning.repository_id.is_(None),
                ),
            )
            .order_by(Learning.created_at.asc())
        )
        .all()
    )
    active_learnings = [
        ActiveLearning(
            id=str(lr.id),
            pattern_summary=lr.pattern_summary,
            rule_guidance=lr.rule_guidance,
            scope=lr.scope.value,
            feedback_action=fb_action.value if fb_action is not None else None,
        )
        for lr, fb_action in learning_rows
    ]
    return active_rules, active_learnings


def execute_python_review(review_id: uuid.UUID, project_dir: Path, db: Session) -> Review:
    """Execute deterministic parsing/scanning plus the 8-agent AI investigation & verification pipeline."""
    review = db.get(Review, review_id)
    if review is None:
        raise ValueError(f"Review {review_id} not found.")

    started_perf = time.perf_counter()
    try:
        # 1. Parsing: Python AST + Tree-sitter CST + Module Dependency Graph
        review.status = ReviewStatus.PARSING
        db.commit()

        parsed_files, ast_signals = parse_python_project(project_dir)
        ts_analyses = parse_with_treesitter(project_dir)
        dep_graph = build_dependency_graph(parsed_files)

        for pf in parsed_files:
            db.add(
                ChangedFile(
                    review_id=review.id,
                    organization_id=review.organization_id,
                    file_path=pf.file_path,
                    change_type=ChangeType.ADDED,
                    language="python",
                    additions=pf.line_count,
                    deletions=0,
                    patch_hash=pf.sha256,
                )
            )

        # 2. Deterministic Static, Security, Performance, and Quality Scanning
        review.status = ReviewStatus.SCANNING
        db.commit()

        ruff_signals = run_ruff_analysis(project_dir)
        bandit_signals = run_bandit_analysis(project_dir)
        semgrep_signals = run_semgrep_analysis(project_dir)
        secret_signals = scan_for_secrets(project_dir)
        perf_signals = run_static_performance_analysis(project_dir)
        quality_signals, quality_metrics = run_code_quality_analysis(project_dir)

        all_signals = (
            ast_signals
            + ruff_signals
            + bandit_signals
            + semgrep_signals
            + secret_signals
            + perf_signals
            + quality_signals
        )

        # 3. AI Multi-Agent Investigation & Verification
        review.status = ReviewStatus.INVESTIGATING
        db.commit()

        active_rules, active_learnings = _load_active_rules_and_learnings(
            db,
            organization_id=review.organization_id,
            repository_id=review.repository_id,
        )

        pipeline_result = run_multi_agent_pipeline(
            project_root=project_dir,
            parsed_files=parsed_files,
            ts_analyses=ts_analyses,
            dep_graph=dep_graph,
            raw_signals=all_signals,
            quality_metrics=quality_metrics,
            cache=_ANALYSIS_CACHE,
            active_rules=active_rules,
            active_learnings=active_learnings,
            organization_id=review.organization_id,
        )

        # 4. Persist Verified Findings & Evidence
        review.status = ReviewStatus.VERIFYING
        db.commit()

        seen_fix_patches: set[tuple[str, str]] = set()
        for mf in pipeline_result.verified_findings:
            finding_row = Finding(
                review_id=review.id,
                organization_id=review.organization_id,
                repository_id=review.repository_id,
                code=mf.code,
                engine_name=mf.engine_name,
                category=mf.category,
                title=mf.title,
                description=mf.description,
                impact=mf.impact,
                file_path=mf.file_path,
                start_line=mf.start_line,
                end_line=mf.end_line,
                severity=mf.severity,
                confidence=mf.confidence,
                verification_status=mf.verification_status,
                cwe_id=mf.cwe_id,
                owasp_category=mf.owasp_category,
                fingerprint_hash=mf.fingerprint_hash,
            )
            db.add(finding_row)
            db.flush()

            for ev in mf.evidence_items:
                db.add(
                    Evidence(
                        finding_id=finding_row.id,
                        organization_id=review.organization_id,
                        source_type=ev.source_type,
                        summary=ev.summary,
                        code_snippet=ev.code_snippet,
                        metadata_json=ev.metadata_json,
                    )
                )

            proposed_fix = generate_fix_for_finding(finding=finding_row, project_dir=project_dir)
            if proposed_fix is not None:
                patch_key = (proposed_fix.target_file, proposed_fix.diff_patch)
                if patch_key not in seen_fix_patches:
                    seen_fix_patches.add(patch_key)
                    db.add(
                        SuggestedFix(
                            finding_id=finding_row.id,
                            organization_id=review.organization_id,
                            diff_patch=proposed_fix.diff_patch,
                            explanation=proposed_fix.explanation,
                            generated_test_code=proposed_fix.generated_test_code,
                            verification_status=FixVerificationStatus.PENDING,
                        )
                    )

        review.quality_score = pipeline_result.quality_score
        review.token_usage = pipeline_result.token_usage
        review.latency_ms = max(1, int((time.perf_counter() - started_perf) * 1000))
        review.status = ReviewStatus.COMPLETED
        review.completed_at = datetime.now(UTC)
        db.commit()
        db.refresh(review)

        logger.info(
            "Multi-agent Python review completed",
            extra={
                "extra_data": {
                    "review_id": str(review.id),
                    "files_count": len(parsed_files),
                    "findings_count": len(pipeline_result.verified_findings),
                    "rejected_ungrounded": len(pipeline_result.rejected_candidates),
                    "agents": pipeline_result.agents_executed,
                    "quality_score": review.quality_score,
                    "latency_ms": review.latency_ms,
                }
            },
        )
        return review
    except Exception as exc:
        logger.exception(
            "Python review pipeline failed",
            extra={"extra_data": {"review_id": str(review_id), "error": str(exc)}},
        )
        review.status = ReviewStatus.FAILED
        review.latency_ms = max(1, int((time.perf_counter() - started_perf) * 1000))
        review.completed_at = datetime.now(UTC)
        db.commit()
        raise
