"""Test Analyst Agent: identifies untested functions and high-risk coverage gaps."""

from pathlib import Path

from ai.agents.schemas import CandidateFinding, TestGapItem
from engines.code_parser.treesitter_parser import TreeSitterFileAnalysis


class TestAnalystAgent:
    name = "test_analyst"

    def analyze(
        self,
        *,
        ts_analyses: list[TreeSitterFileAnalysis],
        findings: list[CandidateFinding],
    ) -> list[TestGapItem]:
        """Identify non-test functions without matching test references, prioritizing risky files."""
        test_sources_calls: set[str] = set()
        test_files_exist = False
        for item in ts_analyses:
            if Path(item.file_path).name.startswith("test_") or "/tests/" in item.file_path:
                test_files_exist = True
                test_sources_calls.update(item.calls)

        risky_files = {
            f.file_path
            for f in findings
            if f.severity.value in {"critical", "high", "medium"}
        }

        gaps: list[TestGapItem] = []
        for item in ts_analyses:
            fname = Path(item.file_path).name
            if fname.startswith("test_") or "/tests/" in item.file_path:
                continue
            for fn in item.functions:
                fn_name = fn["name"]
                if fn_name.startswith("_"):
                    continue
                is_tested = any(fn_name == c or c.endswith(f".{fn_name}") for c in test_sources_calls)
                if not is_tested:
                    priority = "high" if item.file_path in risky_files else "medium"
                    reason = (
                        "Function resides in a module with active findings and has no detected test calls."
                        if item.file_path in risky_files
                        else (
                            "No test invocation detected in uploaded test modules."
                            if test_files_exist
                            else "Project snapshot includes no test files covering this function."
                        )
                    )
                    gaps.append(
                        TestGapItem(
                            file_path=item.file_path,
                            function_name=fn_name,
                            start_line=fn["start_line"],
                            end_line=fn["end_line"],
                            reason=reason,
                            priority=priority,
                        )
                    )
        return gaps[:25]
