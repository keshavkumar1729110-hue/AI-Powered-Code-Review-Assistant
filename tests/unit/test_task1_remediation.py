"""Unit regression tests for Task 1 Backend and Security Remediation items."""

import json
import uuid
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy.dialects import postgresql

from ai.agents.pipeline import run_multi_agent_pipeline
from ai.agents.schemas import ActiveLearning, ActiveReviewRule
from ai.cache import AnalysisCache
from ai.model_router.provider import GeminiProvider, LLMProvider, LLMResponse, ModelRouter
from backend.authentication.revocation import TokenRevocationStore
from backend.authentication.security import create_access_token, decode_token
from backend.core.errors import AuthenticationError
from backend.db.session import _apply_rls_on_transaction_begin, set_rls_org_context
from engines.code_parser.dependency_graph import build_dependency_graph
from engines.code_parser.python_ast import parse_python_project
from engines.code_parser.treesitter_parser import parse_with_treesitter
from integrations.github.client import GitHubClient


class _CountingLLMProvider(LLMProvider):
    provider_name = "counting_test"

    def __init__(self, payload: dict | None = None) -> None:
        self.payload = payload or {"findings": []}
        self.prompts: list[str] = []
        self.call_count = 0

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        max_tokens: int = 1200,
    ) -> LLMResponse:
        self.call_count += 1
        self.prompts.append(user_prompt)
        return LLMResponse(
            content=json.dumps(self.payload),
            parsed_json=self.payload,
            prompt_tokens=50,
            completion_tokens=20,
            model=model,
            provider=self.provider_name,
        )


def test_gemini_provider_sends_api_key_in_header_not_query_param() -> None:
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"findings": []}' }]}}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
            },
        )

    secret_key = "AIzaSyTestSecretHeaderKey123456"
    provider = GeminiProvider(api_key=secret_key, transport=httpx.MockTransport(handler))
    resp = provider.complete_json(
        system_prompt="sys",
        user_prompt="usr",
        model="gemini-2.5-flash",
    )
    assert resp.parsed_json == {"findings": []}
    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert req.headers.get("x-goog-api-key") == secret_key
    assert "key" not in req.url.params
    assert secret_key not in str(req.url)


def test_github_client_paginates_pr_files_and_issue_comments() -> None:
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_pages.append(str(request.url))
        if request.url.path == "/repos/acme/app/pulls/12/files":
            page = request.url.params.get("page", "1")
            if page == "1":
                return httpx.Response(
                    200,
                    json=[{"filename": "mod_a.py", "status": "modified", "additions": 1, "deletions": 0}],
                    headers={"Link": '<https://api.github.com/repos/acme/app/pulls/12/files?page=2>; rel="next"'},
                )
            if page == "2":
                return httpx.Response(
                    200,
                    json=[{"filename": "README.md", "status": "modified", "additions": 2, "deletions": 0}],
                    headers={"Link": '<https://api.github.com/repos/acme/app/pulls/12/files?page=3>; rel="next"'},
                )
            return httpx.Response(
                200,
                json=[{"filename": "mod_b.py", "status": "added", "additions": 3, "deletions": 0}],
            )
        if request.url.path.startswith("/repos/acme/app/contents/"):
            import base64

            b64 = base64.b64encode(b"x = 1\n").decode()
            return httpx.Response(200, json={"content": b64})
        if request.url.path == "/repos/acme/app/issues/12/comments":
            page = request.url.params.get("page", "1")
            if page == "1":
                return httpx.Response(
                    200,
                    json=[{"id": 1, "body": "first"}],
                    headers={"Link": '<https://api.github.com/repos/acme/app/issues/12/comments?page=2>; rel="next"'},
                )
            return httpx.Response(200, json=[{"id": 2, "body": "second"}])
        return httpx.Response(404)

    client = GitHubClient(token="ghs_test", transport=httpx.MockTransport(handler))
    files = client.list_pull_request_files(
        repo_full_name="acme/app",
        pr_number=12,
        head_sha="deadbeef1234",
    )
    assert [f.filename for f in files] == ["mod_a.py", "README.md", "mod_b.py"]
    assert files[0].content == "x = 1\n"
    assert files[1].content is None
    assert files[2].content == "x = 1\n"

    comments = client.list_issue_comments(repo_full_name="acme/app", pr_number=12)
    assert [c["id"] for c in comments] == [1, 2]


def test_pipeline_applies_review_rules_learnings_and_analysis_cache(tmp_path: Path) -> None:
    src = tmp_path / "worker.py"
    src.write_text(
        "def run(expr):\n"
        "    return eval(expr)\n",
        encoding="utf-8",
    )
    parsed, ast_sigs = parse_python_project(tmp_path)
    ts = parse_with_treesitter(tmp_path)
    dep_graph = build_dependency_graph(parsed)

    ast_rule = ActiveReviewRule(
        id="11111111-1111-1111-1111-111111111111",
        name="Disallow dynamic eval",
        description="Dynamic eval is forbidden in production workers.",
        rule_type="ast_policy",
        rule_payload={"forbidden_calls": ["eval"], "category": "security"},
        severity_override="critical",
    )
    nl_rule = ActiveReviewRule(
        id="22222222-2222-2222-2222-222222222222",
        name="Explicit validation",
        description="Require schema validation on worker inputs.",
        rule_type="natural_language_guideline",
        rule_payload={},
    )
    gate_rule = ActiveReviewRule(
        id="33333333-3333-3333-3333-333333333333",
        name="Block critical findings",
        description="Block critical severity findings.",
        rule_type="quality_gate",
        rule_payload={"block_severity": "critical"},
    )
    helpful_learning = ActiveLearning(
        id="44444444-4444-4444-4444-444444444444",
        pattern_summary="security: eval call in worker.py",
        rule_guidance="Always flag eval() unless inside isolated parser.",
        scope="repo",
        feedback_action="helpful",
    )

    provider = _CountingLLMProvider()
    router = ModelRouter(provider=provider)
    cache = AnalysisCache()
    org_id = uuid.uuid4()

    out1 = run_multi_agent_pipeline(
        project_root=tmp_path,
        parsed_files=parsed,
        ts_analyses=ts,
        dep_graph=dep_graph,
        raw_signals=ast_sigs,
        router=router,
        cache=cache,
        active_rules=[ast_rule, nl_rule, gate_rule],
        active_learnings=[helpful_learning],
        organization_id=org_id,
    )
    assert out1.token_usage["cache_hit"] is False
    assert out1.token_usage["applied_rules_count"] == 3
    assert out1.token_usage["applied_learnings_count"] == 1
    assert out1.token_usage["quality_gate"]["passed"] is False
    assert any("forbidden call 'eval'" in f.title and f.severity.value == "critical" for f in out1.verified_findings)
    assert any("Require schema validation on worker inputs." in p for p in provider.prompts)
    assert any("Always flag eval()" in p for p in provider.prompts)

    calls_after_first = provider.call_count
    assert calls_after_first > 0

    # Second identical run must hit AnalysisCache.get() without invoking LLM again
    out2 = run_multi_agent_pipeline(
        project_root=tmp_path,
        parsed_files=parsed,
        ts_analyses=ts,
        dep_graph=dep_graph,
        raw_signals=ast_sigs,
        router=router,
        cache=cache,
        active_rules=[ast_rule, nl_rule, gate_rule],
        active_learnings=[helpful_learning],
        organization_id=org_id,
    )
    assert out2.token_usage["cache_hit"] is True
    assert provider.call_count == calls_after_first
    assert len(out2.verified_findings) == len(out1.verified_findings)

    # Adding a false_positive learning invalidates cache and suppresses the matching finding
    fp_learning = ActiveLearning(
        id="55555555-5555-5555-5555-555555555555",
        pattern_summary="custom_ast_policy: Disallow dynamic eval: forbidden call 'eval' in worker.py",
        rule_guidance="Approved sandbox expression evaluator.",
        scope="repo",
        feedback_action="false_positive",
    )
    out3 = run_multi_agent_pipeline(
        project_root=tmp_path,
        parsed_files=parsed,
        ts_analyses=ts,
        dep_graph=dep_graph,
        raw_signals=ast_sigs,
        router=router,
        cache=cache,
        active_rules=[ast_rule, nl_rule, gate_rule],
        active_learnings=[fp_learning],
        organization_id=org_id,
    )
    assert out3.token_usage["cache_hit"] is False
    assert not any("forbidden call 'eval'" in f.title for f in out3.verified_findings)
    assert any("Suppressed by active repo learning" in r["reason"] for r in out3.rejected_candidates)


def test_redis_backed_jwt_revocation_store(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_redis_data: dict[str, str] = {}

    class _FakeRedis:
        def ping(self) -> bool:
            return True

        def setex(self, key: str, ttl: int, value: str) -> None:
            fake_redis_data[key] = value

        def exists(self, key: str) -> int:
            return 1 if key in fake_redis_data else 0

        def close(self) -> None:
            return None

    store = TokenRevocationStore()
    monkeypatch.setattr(TokenRevocationStore, "_redis_client", staticmethod(lambda: _FakeRedis()))

    uid = uuid.uuid4()
    token = create_access_token(uid, "revoked@sentinel.dev")
    payload = decode_token(token, expected_type="access", check_revocation=False)

    assert not store.is_revoked(payload["jti"])
    store.revoke(payload["jti"], ttl_seconds=600)
    assert f"sentinel:jwt_revoked:{payload['jti']}" in fake_redis_data
    assert store.is_revoked(payload["jti"])

    monkeypatch.setattr(
        "backend.authentication.security.is_token_revoked",
        lambda jti: store.is_revoked(jti),
    )
    with pytest.raises(AuthenticationError, match="revoked"):
        decode_token(token, expected_type="access")


def test_rls_migration_is_fail_closed_and_session_reapplies_context() -> None:
    import importlib

    mig = importlib.import_module("backend.db.migrations.versions.0002_harden_rls_policies")
    executed_sql: list[str] = []

    class _FakeOp:
        @staticmethod
        def get_bind():
            return MagicMock(dialect=postgresql.dialect())

        @staticmethod
        def execute(sql: str) -> None:
            executed_sql.append(sql)

    orig_op = mig.op
    mig.op = _FakeOp
    try:
        mig.upgrade()
    finally:
        mig.op = orig_op

    joined = "\n".join(executed_sql)
    assert "current_org_id() IS NULL OR" not in joined
    assert "FORCE ROW LEVEL SECURITY" in joined
    assert "current_org_id() IS NOT NULL AND organization_id = current_org_id()" in joined
    assert "resolve_github_repository_org" in joined
    for table in mig.ALL_TENANT_TABLES:
        assert f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in executed_sql

    # Verify PostgreSQL session helper stores rls_org_id and re-applies on after_begin
    mock_session = MagicMock()
    mock_session.info = {}
    mock_session.get_bind.return_value = MagicMock(dialect=postgresql.dialect())
    org_id = uuid.uuid4()
    set_rls_org_context(mock_session, org_id)
    assert mock_session.info["rls_org_id"] == str(org_id)
    assert mock_session.execute.called

    mock_conn = MagicMock()
    mock_conn.dialect = postgresql.dialect()
    _apply_rls_on_transaction_begin(mock_session, None, mock_conn)
    assert mock_conn.execute.called
