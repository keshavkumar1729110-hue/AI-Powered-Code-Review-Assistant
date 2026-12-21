"""Bug Analyst Agent: investigates logic errors, boundary conditions, null/exception handling."""

from pathlib import Path

from ai.agents.base import run_llm_specialist, signals_to_candidates
from ai.agents.schemas import CandidateFinding
from ai.model_router.provider import ModelRouter
from engines.signals import RawSignal


class BugAnalystAgent:
    name = "bug_analyst"

    _INSTRUCTION = (
        "You are the Sentinel AI Bug Analyst. Focus strictly on genuine logic bugs, "
        "off-by-one boundaries, None/null dereferences, uninitialized state, swallowed errors, "
        "and broken control flow. Do not emit style nitpicks."
    )

    def analyze(
        self,
        *,
        router: ModelRouter,
        files_map: dict[str, str],
        deterministic_signals: list[RawSignal],
        project_root: Path,
        guidelines_context: str = "",
    ) -> list[CandidateFinding]:
        bug_signals = [
            s
            for s in deterministic_signals
            if s.category in {"syntax_error", "logic_error", "bug_risk", "error_handling"}
        ]
        candidates = signals_to_candidates(bug_signals, self.name)

        llm_candidates = run_llm_specialist(
            router=router,
            agent_name=self.name,
            role_instruction=self._INSTRUCTION,
            files_map=files_map,
            signals_context=[
                {"file": s.file_path, "line": s.start_line, "rule": s.rule_id, "title": s.title}
                for s in bug_signals
            ],
            project_root=project_root,
            tier="reasoning",
            guidelines_context=guidelines_context,
        )
        candidates.extend(llm_candidates)
        return candidates
