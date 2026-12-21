"""Code Quality Analyst Agent: cyclomatic complexity, modularity, and maintainability."""

from pathlib import Path

from ai.agents.base import run_llm_specialist, signals_to_candidates
from ai.agents.schemas import CandidateFinding
from ai.model_router.provider import ModelRouter
from engines.signals import RawSignal


class CodeQualityAnalystAgent:
    name = "code_quality_analyst"

    _INSTRUCTION = (
        "You are the Sentinel AI Code Quality Analyst. Identify high-complexity functions, "
        "duplicated logic, dead code, and poor error/resource cleanup. Ignore trivial formatting."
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
        qual_signals = [
            s
            for s in deterministic_signals
            if s.category in {"code_quality", "style_or_lint"}
        ]
        candidates = signals_to_candidates(qual_signals, self.name)

        llm_candidates = run_llm_specialist(
            router=router,
            agent_name=self.name,
            role_instruction=self._INSTRUCTION,
            files_map=files_map,
            signals_context=[
                {"file": s.file_path, "line": s.start_line, "rule": s.rule_id, "title": s.title}
                for s in qual_signals
            ],
            project_root=project_root,
            tier="fast",
            guidelines_context=guidelines_context,
        )
        candidates.extend(llm_candidates)
        return candidates
