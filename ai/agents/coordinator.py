"""Coordinator Agent: plans specialist dispatch, skips non-code files, enforces token caps."""

from pathlib import Path

from ai.agents.schemas import AgentPlan
from engines.code_parser.python_ast import ParsedFileSummary
from engines.signals import RawSignal

_SKIP_FILENAMES = {"__init__.py", "setup.py", "conftest.py"}


class CoordinatorAgent:
    """Deterministically schedules specialist agents and prioritizes files within token budgets."""

    name = "coordinator"

    def plan(
        self,
        *,
        parsed_files: list[ParsedFileSummary],
        raw_signals: list[RawSignal],
        token_budget: int = 40000,
    ) -> AgentPlan:
        signal_counts: dict[str, int] = {}
        for sig in raw_signals:
            signal_counts[sig.file_path] = signal_counts.get(sig.file_path, 0) + 1

        prioritized: list[str] = []
        skipped: list[str] = []

        # Prioritize files with signals or larger non-empty source modules
        scored = sorted(
            parsed_files,
            key=lambda pf: (
                -signal_counts.get(pf.file_path, 0),
                -pf.line_count,
                pf.file_path,
            ),
        )
        for pf in scored:
            fname = Path(pf.file_path).name
            if pf.line_count == 0 or (fname in _SKIP_FILENAMES and pf.line_count < 5):
                skipped.append(pf.file_path)
            else:
                prioritized.append(pf.file_path)

        has_non_test_code = any(
            not Path(p).name.startswith("test_") for p in prioritized
        )
        return AgentPlan(
            run_bug=bool(prioritized),
            run_security=bool(prioritized),
            run_performance=has_non_test_code,
            run_quality=bool(prioritized),
            run_test=has_non_test_code,
            run_architecture=len(parsed_files) >= 2,
            prioritized_files=prioritized[:20],
            skipped_files=skipped,
            token_budget=token_budget,
        )
