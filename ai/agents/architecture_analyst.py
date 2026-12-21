"""Architecture Analyst Agent: cross-file dependency graph, cycles, and impact summary."""

from ai.agents.schemas import CandidateFinding, ImpactReport
from backend.db.models import EvidenceSourceType, Severity, VerificationStatus
from engines.code_parser.dependency_graph import DependencyGraphReport


class ArchitectureAnalystAgent:
    name = "architecture_analyst"

    def analyze(
        self,
        *,
        graph: DependencyGraphReport,
    ) -> tuple[ImpactReport, list[CandidateFinding]]:
        candidates: list[CandidateFinding] = []

        for cycle in graph.circular_dependencies:
            entry_file = cycle[0]
            cycle_str = " -> ".join(cycle)
            candidates.append(
                CandidateFinding(
                    agent_name=self.name,
                    rule_id="ARCH-CIRCULAR-IMPORT",
                    category="architecture",
                    title=f"Circular module dependency detected ({len(cycle) - 1}-node cycle)",
                    severity=Severity.MEDIUM,
                    confidence=0.95,
                    file_path=entry_file,
                    start_line=1,
                    end_line=1,
                    description=(
                        f"Static import graph detected a circular dependency cycle: {cycle_str}. "
                        "Circular imports can trigger ImportError at startup depending on import order."
                    ),
                    impact="Tight coupling and fragile module initialization order.",
                    evidence_source=EvidenceSourceType.AST,
                    evidence_summary=f"Resolved import cycle across project modules: {cycle_str}",
                    verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
                    is_deterministic=True,
                    metadata={"cycle": cycle},
                )
            )

        summary = (
            f"Analyzed {len(graph.nodes)} module(s) with {len(graph.edges)} internal import edge(s) "
            f"and {len(graph.circular_dependencies)} circular dependency cycle(s)."
        )
        report = ImpactReport(
            modules_count=len(graph.nodes),
            edges_count=len(graph.edges),
            circular_dependencies=graph.circular_dependencies,
            high_fan_in_modules=graph.high_fan_in_modules,
            summary=summary,
        )
        return report, candidates
