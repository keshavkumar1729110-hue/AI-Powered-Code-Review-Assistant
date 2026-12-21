"""Security Analyst Agent: injection, authz/authn, secret exposure, and reachability."""

from pathlib import Path

from ai.agents.base import run_llm_specialist, signals_to_candidates
from ai.agents.schemas import CandidateFinding
from ai.model_router.provider import ModelRouter
from engines.signals import RawSignal


class SecurityAnalystAgent:
    name = "security_analyst"

    _INSTRUCTION = (
        "You are the Sentinel AI Security Analyst. Identify injection flaws, unsafe deserialization, "
        "broken authorization, path traversal, weak cryptography, and exposed credentials. "
        "Include CWE ID (e.g. CWE-89) and OWASP Top 10 category when applicable."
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
        sec_signals = [
            s for s in deterministic_signals if s.category in {"security", "secret_exposure"}
        ]
        candidates = signals_to_candidates(sec_signals, self.name)

        llm_candidates = run_llm_specialist(
            router=router,
            agent_name=self.name,
            role_instruction=self._INSTRUCTION,
            files_map=files_map,
            signals_context=[
                {
                    "file": s.file_path,
                    "line": s.start_line,
                    "rule": s.rule_id,
                    "cwe": s.cwe_id,
                    "title": s.title,
                }
                for s in sec_signals
            ],
            project_root=project_root,
            tier="reasoning",
            guidelines_context=guidelines_context,
        )
        candidates.extend(llm_candidates)
        return candidates
