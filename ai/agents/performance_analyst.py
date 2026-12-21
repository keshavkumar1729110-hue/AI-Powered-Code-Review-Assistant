"""Performance Analyst Agent: static complexity, blocking async I/O, and N+1 detection."""

from pathlib import Path

from ai.agents.base import run_llm_specialist, signals_to_candidates
from ai.agents.schemas import CandidateFinding
from ai.model_router.provider import ModelRouter
from engines.signals import RawSignal


class PerformanceAnalystAgent:
    name = "performance_analyst"

    _INSTRUCTION = (
        "You are the Sentinel AI Performance Analyst. Focus on algorithmic complexity (O(n^2)+), "
        "N+1 database query patterns, blocking calls in async coroutines, and unbounded memory copies. "
        "Explicitly note in descriptions that findings are static estimates."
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
        perf_signals = [s for s in deterministic_signals if s.category == "performance"]
        candidates = signals_to_candidates(perf_signals, self.name)

        llm_candidates = run_llm_specialist(
            router=router,
            agent_name=self.name,
            role_instruction=self._INSTRUCTION,
            files_map=files_map,
            signals_context=[
                {"file": s.file_path, "line": s.start_line, "rule": s.rule_id, "title": s.title}
                for s in perf_signals
            ],
            project_root=project_root,
            tier="fast",
            guidelines_context=guidelines_context,
        )
        candidates.extend(llm_candidates)
        return candidates
