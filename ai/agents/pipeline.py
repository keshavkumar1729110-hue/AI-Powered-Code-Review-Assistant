"""Multi-agent AI review pipeline orchestrating all 8 logical agents."""

import hashlib
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ai.agents.architecture_analyst import ArchitectureAnalystAgent
from ai.agents.bug_analyst import BugAnalystAgent
from ai.agents.code_quality_analyst import CodeQualityAnalystAgent
from ai.agents.coordinator import CoordinatorAgent
from ai.agents.performance_analyst import PerformanceAnalystAgent
from ai.agents.report_agent import ReportAgent
from ai.agents.rules_engine import (
    apply_learnings_to_candidates,
    apply_severity_overrides_and_quality_gates,
    build_rules_and_learnings_prompt_context,
    compute_rule_set_hash,
    evaluate_deterministic_rules,
)
from ai.agents.schemas import (
    ActiveLearning,
    ActiveReviewRule,
    CandidateFinding,
    ImpactReport,
    TestGapItem,
)
from ai.agents.security_analyst import SecurityAnalystAgent
from ai.agents.test_analyst import TestAnalystAgent
from ai.agents.verification_agent import VerificationAgent
from ai.cache import AnalysisCache
from ai.model_router.provider import ModelRouter
from ai.prompts.security import PROMPT_VERSION
from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from backend.findings.service import MergedEvidence, MergedFinding
from engines.code_parser.dependency_graph import DependencyGraphReport
from engines.code_parser.python_ast import ParsedFileSummary
from engines.code_parser.treesitter_parser import TreeSitterFileAnalysis
from engines.signals import RawSignal


@dataclass
class PipelineOutput:
    verified_findings: list[MergedFinding]
    rejected_candidates: list[dict[str, Any]]
    impact_report: ImpactReport
    test_gaps: list[TestGapItem]
    report_summary: dict[str, Any]
    quality_score: float
    agents_executed: list[str] = field(default_factory=list)
    token_usage: dict[str, Any] = field(default_factory=dict)


def _serialize_pipeline_output(output: PipelineOutput) -> dict[str, Any]:
    return {
        "verified_findings": [
            {
                "code": vf.code,
                "engine_name": vf.engine_name,
                "category": vf.category,
                "title": vf.title,
                "description": vf.description,
                "impact": vf.impact,
                "file_path": vf.file_path,
                "start_line": vf.start_line,
                "end_line": vf.end_line,
                "severity": vf.severity.value,
                "confidence": vf.confidence,
                "verification_status": vf.verification_status.value,
                "cwe_id": vf.cwe_id,
                "owasp_category": vf.owasp_category,
                "fingerprint_hash": vf.fingerprint_hash,
                "evidence_items": [
                    {
                        "source_type": ev.source_type.value,
                        "summary": ev.summary,
                        "code_snippet": ev.code_snippet,
                        "metadata_json": ev.metadata_json,
                    }
                    for ev in vf.evidence_items
                ],
            }
            for vf in output.verified_findings
        ],
        "rejected_candidates": output.rejected_candidates,
        "impact_report": output.impact_report.model_dump(mode="json"),
        "test_gaps": [tg.model_dump(mode="json") for tg in output.test_gaps],
        "report_summary": output.report_summary,
        "quality_score": output.quality_score,
        "agents_executed": output.agents_executed,
        "token_usage": output.token_usage,
    }


def _deserialize_pipeline_output(cached: dict[str, Any]) -> PipelineOutput:
    findings: list[MergedFinding] = []
    for raw_f in cached.get("verified_findings", []):
        ev_items = [
            MergedEvidence(
                source_type=EvidenceSourceType(ev["source_type"]),
                summary=ev["summary"],
                code_snippet=ev.get("code_snippet"),
                metadata_json=ev.get("metadata_json") or {},
            )
            for ev in raw_f.get("evidence_items", [])
        ]
        findings.append(
            MergedFinding(
                code=raw_f["code"],
                engine_name=raw_f["engine_name"],
                category=raw_f["category"],
                title=raw_f["title"],
                description=raw_f["description"],
                impact=raw_f["impact"],
                file_path=raw_f["file_path"],
                start_line=int(raw_f["start_line"]),
                end_line=int(raw_f["end_line"]),
                severity=Severity(raw_f["severity"]),
                confidence=float(raw_f["confidence"]),
                verification_status=VerificationStatus(raw_f["verification_status"]),
                cwe_id=raw_f.get("cwe_id"),
                owasp_category=raw_f.get("owasp_category"),
                fingerprint_hash=raw_f["fingerprint_hash"],
                evidence_items=ev_items,
            )
        )

    token_usage = dict(cached.get("token_usage") or {})
    token_usage["cache_hit"] = True
    return PipelineOutput(
        verified_findings=findings,
        rejected_candidates=list(cached.get("rejected_candidates") or []),
        impact_report=ImpactReport(**(cached.get("impact_report") or {"modules_count": 0, "edges_count": 0, "summary": ""})),
        test_gaps=[TestGapItem(**tg) for tg in (cached.get("test_gaps") or [])],
        report_summary=dict(cached.get("report_summary") or {}),
        quality_score=float(cached.get("quality_score") or 100.0),
        agents_executed=list(cached.get("agents_executed") or []),
        token_usage=token_usage,
    )


def _build_pipeline_cache_key(
    *,
    analysis_cache: AnalysisCache,
    parsed_files: list[ParsedFileSummary],
    raw_signals: list[RawSignal],
    active_rules: list[ActiveReviewRule],
    active_learnings: list[ActiveLearning],
    model_router: ModelRouter,
    organization_id: uuid.UUID | None,
) -> str:
    files_digest = hashlib.sha256(
        "\n".join(sorted(f"{pf.file_path}:{pf.sha256}" for pf in parsed_files)).encode("utf-8")
    ).hexdigest()
    rule_set_hash = compute_rule_set_hash(active_rules, active_learnings)
    signals_digest = hashlib.sha256(
        "\n".join(
            sorted(f"{s.rule_id}:{s.file_path}:{s.start_line}:{s.severity.value}" for s in raw_signals)
        ).encode("utf-8")
    ).hexdigest()
    model_sig = (
        f"{model_router.provider.provider_name}:"
        f"{model_router.fast_model}:{model_router.reasoning_model}:{model_router.is_llm_active}"
    )
    scope_part = str(organization_id) if organization_id is not None else "global"
    combined_rule_ctx = f"{rule_set_hash}:{signals_digest[:16]}:{model_sig}:{scope_part}"
    return analysis_cache.build_key(files_digest, combined_rule_ctx, PROMPT_VERSION, "pipeline")


def run_multi_agent_pipeline(
    *,
    project_root: Path,
    parsed_files: list[ParsedFileSummary],
    ts_analyses: list[TreeSitterFileAnalysis],
    dep_graph: DependencyGraphReport,
    raw_signals: list[RawSignal],
    quality_metrics: dict[str, float] | None = None,
    router: ModelRouter | None = None,
    cache: AnalysisCache | None = None,
    active_rules: list[ActiveReviewRule] | None = None,
    active_learnings: list[ActiveLearning] | None = None,
    organization_id: uuid.UUID | None = None,
) -> PipelineOutput:
    """Coordinate specialist agents, verify claims, prevent duplicates, and summarize."""
    model_router = router or ModelRouter()
    analysis_cache = cache or AnalysisCache()
    rules_list = list(active_rules or [])
    learnings_list = list(active_learnings or [])

    cache_key: str | None = None
    if parsed_files:
        cache_key = _build_pipeline_cache_key(
            analysis_cache=analysis_cache,
            parsed_files=parsed_files,
            raw_signals=raw_signals,
            active_rules=rules_list,
            active_learnings=learnings_list,
            model_router=model_router,
            organization_id=organization_id,
        )
        cached_payload = analysis_cache.get(cache_key)
        if isinstance(cached_payload, dict) and "verified_findings" in cached_payload:
            return _deserialize_pipeline_output(cached_payload)

    # Read source files and evaluate active deterministic ReviewRule policies
    all_files_map: dict[str, str] = {}
    for pf in parsed_files:
        abs_path = project_root / pf.file_path
        if abs_path.is_file():
            all_files_map[pf.file_path] = abs_path.read_text(encoding="utf-8", errors="replace")

    custom_rule_signals = evaluate_deterministic_rules(
        project_root=project_root,
        files_map=all_files_map,
        active_rules=rules_list,
    )
    combined_signals = list(raw_signals) + custom_rule_signals

    coordinator = CoordinatorAgent()
    plan = coordinator.plan(
        parsed_files=parsed_files,
        raw_signals=combined_signals,
        token_budget=model_router.tracker.budget_tokens,
    )

    files_map: dict[str, str] = {
        rel_path: all_files_map[rel_path]
        for rel_path in plan.prioritized_files
        if rel_path in all_files_map
    }
    guidelines_context = build_rules_and_learnings_prompt_context(
        active_rules=rules_list,
        active_learnings=learnings_list,
    )

    file_line_counts = {pf.file_path: max(1, pf.line_count) for pf in parsed_files}
    agents_executed: list[str] = [coordinator.name]
    all_candidates: list[CandidateFinding] = []

    if plan.run_bug:
        agents_executed.append(BugAnalystAgent.name)
        all_candidates.extend(
            BugAnalystAgent().analyze(
                router=model_router,
                files_map=files_map,
                deterministic_signals=combined_signals,
                project_root=project_root,
                guidelines_context=guidelines_context,
            )
        )

    if plan.run_security:
        agents_executed.append(SecurityAnalystAgent.name)
        all_candidates.extend(
            SecurityAnalystAgent().analyze(
                router=model_router,
                files_map=files_map,
                deterministic_signals=combined_signals,
                project_root=project_root,
                guidelines_context=guidelines_context,
            )
        )

    if plan.run_performance:
        agents_executed.append(PerformanceAnalystAgent.name)
        all_candidates.extend(
            PerformanceAnalystAgent().analyze(
                router=model_router,
                files_map=files_map,
                deterministic_signals=combined_signals,
                project_root=project_root,
                guidelines_context=guidelines_context,
            )
        )

    if plan.run_quality:
        agents_executed.append(CodeQualityAnalystAgent.name)
        all_candidates.extend(
            CodeQualityAnalystAgent().analyze(
                router=model_router,
                files_map=files_map,
                deterministic_signals=combined_signals,
                project_root=project_root,
                guidelines_context=guidelines_context,
            )
        )

    impact_report = ImpactReport(
        modules_count=len(dep_graph.nodes),
        edges_count=len(dep_graph.edges),
        circular_dependencies=dep_graph.circular_dependencies,
        high_fan_in_modules=dep_graph.high_fan_in_modules,
        summary="Single-module or empty dependency graph.",
    )
    if plan.run_architecture:
        agents_executed.append(ArchitectureAnalystAgent.name)
        impact_report, arch_candidates = ArchitectureAnalystAgent().analyze(graph=dep_graph)
        all_candidates.extend(arch_candidates)

    filtered_candidates, learning_suppressed, applied_learnings = apply_learnings_to_candidates(
        candidates=all_candidates,
        active_learnings=learnings_list,
    )

    agents_executed.append(VerificationAgent.name)
    verification = VerificationAgent().verify_and_merge(
        candidates=filtered_candidates,
        file_line_counts=file_line_counts,
    )
    rejected_candidates = list(verification.rejected_candidates) + learning_suppressed

    test_gaps: list[TestGapItem] = []
    if plan.run_test:
        agents_executed.append(TestAnalystAgent.name)
        verified_as_candidates = [
            CandidateFinding(
                agent_name=vf.engine_name,
                category=vf.category,
                title=vf.title,
                severity=vf.severity,
                confidence=vf.confidence,
                file_path=vf.file_path,
                start_line=vf.start_line,
                end_line=vf.end_line,
                description=vf.description,
                impact=vf.impact,
                evidence_summary=vf.evidence_items[0].summary if vf.evidence_items else "verified",
                is_deterministic=True,
            )
            for vf in verification.verified_findings
        ]
        test_gaps = TestAnalystAgent().analyze(
            ts_analyses=ts_analyses,
            findings=verified_as_candidates,
        )

    quality_score, quality_gate = apply_severity_overrides_and_quality_gates(
        findings=verification.verified_findings,
        file_count=len(parsed_files),
        active_rules=rules_list,
    )

    agents_executed.append(ReportAgent.name)
    report_summary = ReportAgent().summarize(
        router=model_router,
        findings=verification.verified_findings,
        impact=impact_report,
        test_gaps=test_gaps,
        quality_score=quality_score,
    )
    report_summary["quality_gate"] = quality_gate

    token_usage = {
        **model_router.tracker.to_dict(),
        "agents_executed": agents_executed,
        "rejected_ungrounded_count": len(rejected_candidates),
        "quality_metrics": quality_metrics or {},
        "architecture_impact": impact_report.model_dump(mode="json"),
        "test_gaps": [tg.model_dump(mode="json") for tg in test_gaps],
        "report_summary": report_summary,
        "applied_rules_count": len(rules_list),
        "applied_learnings_count": len(learnings_list),
        "applied_learnings": applied_learnings,
        "quality_gate": quality_gate,
        "cache_hit": False,
    }

    output = PipelineOutput(
        verified_findings=verification.verified_findings,
        rejected_candidates=rejected_candidates,
        impact_report=impact_report,
        test_gaps=test_gaps,
        report_summary=report_summary,
        quality_score=quality_score,
        agents_executed=agents_executed,
        token_usage=token_usage,
    )

    # Record full cache entry only if no LLM outage occurred
    llm_failed_completely = model_router.is_llm_active and model_router.tracker.calls == 0
    if cache_key is not None and not llm_failed_completely:
        analysis_cache.set(cache_key, _serialize_pipeline_output(output))

    return output
