"""Report Agent: synthesizes executive review summary and prioritized action list."""

from typing import Any

from ai.agents.schemas import ImpactReport, TestGapItem
from ai.model_router.provider import ModelRouter
from backend.findings.service import MergedFinding


class ReportAgent:
    name = "report_agent"

    def summarize(
        self,
        *,
        router: ModelRouter,
        findings: list[MergedFinding],
        impact: ImpactReport,
        test_gaps: list[TestGapItem],
        quality_score: float,
    ) -> dict[str, Any]:
        counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
        for f in findings:
            counts[f.severity.value] = counts.get(f.severity.value, 0) + 1

        top_actions = [
            f"{f.code} ({f.severity.value.upper()}) {f.file_path}:{f.start_line} — {f.title}"
            for f in findings[:5]
        ]

        executive_summary = (
            f"Quality Score {quality_score}/100 across {impact.modules_count} Python module(s). "
            f"Detected {len(findings)} verified finding(s): "
            f"{counts['critical']} critical, {counts['high']} high, {counts['medium']} medium, "
            f"{counts['low']} low, {counts['info']} info. "
            f"Identified {len(test_gaps)} untested function gap(s)."
        )

        if router.is_llm_active and findings:
            resp = router.invoke_json(
                system_prompt=(
                    "You are the Sentinel AI Report Agent. Summarize the already-verified findings "
                    "concisely in JSON: {\"executive_summary\": \"...\"}. Do not invent new findings."
                ),
                user_prompt=(
                    f"Stats: {counts}, Quality: {quality_score}/100, "
                    f"Architecture: {impact.summary}, Top items: {top_actions}"
                ),
                tier="fast",
                max_tokens=300,
            )
            if resp.parsed_json and isinstance(resp.parsed_json.get("executive_summary"), str):
                executive_summary = resp.parsed_json["executive_summary"]

        return {
            "executive_summary": executive_summary,
            "priority_actions": top_actions,
            "severity_counts": counts,
        }
