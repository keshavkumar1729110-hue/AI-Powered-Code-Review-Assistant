"""Integration regression tests for Task 1 Backend and Security Remediation."""

import base64
import hashlib
import hmac
import io
import json
import subprocess
import uuid
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api.webhooks import get_github_client
from backend.authentication.revocation import token_revocation_store
from backend.core.config import get_settings
from integrations.github.client import GitHubClient


def _register(client: TestClient, email: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Task1 Tester",
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_jwt_revocation_on_logout_and_refresh_rotation(client: TestClient) -> None:
    token_revocation_store.clear_local()
    reg = _register(client, "revoke1@sentinel.dev", "Revoke Org")
    org_id = reg["organizations"][0]["id"]
    access = reg["access_token"]
    refresh = reg["refresh_token"]

    # Refresh succeeds once and rotates (revokes) old refresh token
    ref1 = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert ref1.status_code == 200
    rotated_access = ref1.json()["data"]["access_token"]
    rotated_refresh = ref1.json()["data"]["refresh_token"]

    # Replaying consumed refresh token is rejected
    ref_replay = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert ref_replay.status_code == 401
    assert "revoked" in ref_replay.json()["error"]["message"].lower()

    # Logout revokes both current access token and rotated refresh token
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {rotated_access}", "X-Organization-ID": org_id},
        json={"refresh_token": rotated_refresh},
    )
    assert logout.status_code == 200

    # Revoked access token is rejected on /auth/me
    me_after_logout = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {rotated_access}"},
    )
    assert me_after_logout.status_code == 401

    # Revoked refresh token is rejected on /auth/refresh
    ref_after_logout = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": rotated_refresh},
    )
    assert ref_after_logout.status_code == 401

    # Original non-revoked access token still works until logged out itself
    me_orig = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me_orig.status_code == 200


def test_rate_limiting_on_auth_and_chat_endpoints(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RATE_LIMIT_AUTH_REQUESTS", "3")
    monkeypatch.setenv("RATE_LIMIT_AUTH_WINDOW_SECONDS", "60")
    monkeypatch.setenv("RATE_LIMIT_CHAT_REQUESTS", "2")
    monkeypatch.setenv("RATE_LIMIT_CHAT_WINDOW_SECONDS", "60")
    get_settings.cache_clear()

    user = _register(client, "ratelimit@sentinel.dev", "RateLimit Org")
    headers = {
        "Authorization": f"Bearer {user['access_token']}",
        "X-Organization-ID": user["organizations"][0]["id"],
    }

    # Auth login rate limit (3 allowed, 4th -> 429)
    for _ in range(3):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "ratelimit@sentinel.dev", "password": "WrongPassword999"},
        )
        assert resp.status_code == 401

    limited_login = client.post(
        "/api/v1/auth/login",
        json={"email": "ratelimit@sentinel.dev", "password": "StrongPassword123!"},
    )
    assert limited_login.status_code == 429
    assert limited_login.json()["error"]["code"] == "rate_limit_exceeded"
    assert "Retry-After" in limited_login.headers

    # Auth register rate limit (1 already used above, 2 more allowed, 4th -> 429)
    _register(client, "ratelimit2@sentinel.dev", "RateLimit Org 2")
    _register(client, "ratelimit3@sentinel.dev", "RateLimit Org 3")
    limited_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "ratelimit4@sentinel.dev",
            "full_name": "Blocked User",
            "password": "StrongPassword123!",
        },
    )
    assert limited_reg.status_code == 429

    # Upload a review so /assistant/chat can resolve a project snapshot
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("app.py", "def ok():\n    return 1\n")
    submit = client.post(
        "/api/v1/reviews",
        headers=headers,
        data={"project_name": "rl-chat-app"},
        files=[("files", ("rl.zip", buf.getvalue(), "application/zip"))],
    )
    assert submit.status_code == 202
    review_id = submit.json()["data"]["review_id"]

    # Chat rate limit (2 allowed, 3rd -> 429)
    for _ in range(2):
        chat_ok = client.post(
            "/api/v1/assistant/chat",
            headers=headers,
            json={"review_id": review_id, "message": "Summarize this file."},
        )
        assert chat_ok.status_code == 200

    limited_chat = client.post(
        "/api/v1/assistant/chat",
        headers=headers,
        json={"review_id": review_id, "message": "One too many."},
    )
    assert limited_chat.status_code == 429
    assert limited_chat.json()["error"]["code"] == "rate_limit_exceeded"


def test_github_issue_comment_webhook_fetches_actual_head_sha_and_filters_actions(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    webhook_secret = "whsec_issue_comment_test_secret_1234"
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", webhook_secret)
    get_settings.cache_clear()

    real_head_sha = "f00dbabe9876543210fedcba9876543210abcdef"
    observed_refs: list[str | None] = []
    pr_py_b64 = base64.b64encode(b"import subprocess\nsubprocess.run('ls', shell=True)\n").decode()

    def gh_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/repos/acme/api/pulls/15":
            return httpx.Response(
                200,
                json={
                    "number": 15,
                    "title": "Real PR Title",
                    "state": "open",
                    "user": {"login": "pr-author"},
                    "head": {"ref": "feat/real-sha", "sha": real_head_sha},
                    "base": {"ref": "main"},
                },
            )
        if request.method == "GET" and path == "/repos/acme/api/pulls/15/files":
            return httpx.Response(
                200,
                json=[{"filename": "runner.py", "status": "modified", "additions": 2, "deletions": 0}],
            )
        if request.method == "GET" and path == "/repos/acme/api/contents/runner.py":
            observed_refs.append(request.url.params.get("ref"))
            return httpx.Response(200, json={"content": pr_py_b64})
        return httpx.Response(404)

    client.app.dependency_overrides[get_github_client] = lambda: GitHubClient(
        token="ghs_test",
        transport=httpx.MockTransport(gh_handler),
    )

    owner = _register(client, "gh_comment@sentinel.dev", "GH Comment Org")
    headers = {
        "Authorization": f"Bearer {owner['access_token']}",
        "X-Organization-ID": owner["organizations"][0]["id"],
    }
    assert (
        client.post(
            "/api/v1/repositories/connect",
            headers=headers,
            json={"provider": "github", "full_name": "acme/api"},
        ).status_code
        == 201
    )

    # 1. Deleted comment action must be ignored
    deleted_payload = json.dumps(
        {
            "action": "deleted",
            "repository": {"full_name": "acme/api"},
            "issue": {"number": 15, "pull_request": {"url": "https://api.github.com/repos/acme/api/pulls/15"}},
            "comment": {"body": "@sentinel-ai review", "user": {"login": "dev", "type": "User"}},
        }
    ).encode()
    del_resp = client.post(
        "/api/v1/webhooks/github",
        content=deleted_payload,
        headers={
            "X-GitHub-Event": "issue_comment",
            "X-GitHub-Delivery": f"del-{uuid.uuid4()}",
            "X-Hub-Signature-256": _sign(deleted_payload, webhook_secret),
        },
    )
    assert del_resp.status_code == 202
    assert del_resp.json()["data"]["ignored"] is True

    # 2. Bot comment must be ignored
    bot_payload = json.dumps(
        {
            "action": "created",
            "repository": {"full_name": "acme/api"},
            "issue": {"number": 15, "pull_request": {"url": "https://api.github.com/repos/acme/api/pulls/15"}},
            "comment": {"body": "@sentinel-ai review", "user": {"login": "bot", "type": "Bot"}},
        }
    ).encode()
    bot_resp = client.post(
        "/api/v1/webhooks/github",
        content=bot_payload,
        headers={
            "X-GitHub-Event": "issue_comment",
            "X-GitHub-Delivery": f"del-{uuid.uuid4()}",
            "X-Hub-Signature-256": _sign(bot_payload, webhook_secret),
        },
    )
    assert bot_resp.status_code == 202
    assert bot_resp.json()["data"]["ignored"] is True

    # 3. Valid created comment fetches real PR head SHA from GitHub
    ok_payload = json.dumps(
        {
            "action": "created",
            "repository": {"full_name": "acme/api"},
            "issue": {"number": 15, "pull_request": {"url": "https://api.github.com/repos/acme/api/pulls/15"}},
            "comment": {"body": "Please run @sentinel-ai review now", "user": {"login": "dev", "type": "User"}},
        }
    ).encode()
    ok_resp = client.post(
        "/api/v1/webhooks/github",
        content=ok_payload,
        headers={
            "X-GitHub-Event": "issue_comment",
            "X-GitHub-Delivery": f"del-{uuid.uuid4()}",
            "X-Hub-Signature-256": _sign(ok_payload, webhook_secret),
        },
    )
    assert ok_resp.status_code == 202, ok_resp.text
    assert ok_resp.json()["data"]["accepted"] is True
    assert observed_refs == [real_head_sha]


def test_fix_verification_dispatches_via_celery_with_org_rls_context(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = _register(client, "celeryfix@sentinel.dev", "Celery Fix Org")
    org_id = owner["organizations"][0]["id"]
    headers = {
        "Authorization": f"Bearer {owner['access_token']}",
        "X-Organization-ID": org_id,
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "store.py",
            "def collect(item, bucket=[]):\n    bucket.append(item)\n    return bucket\n",
        )
        zf.writestr(
            "test_store.py",
            "from store import collect\ndef test_ok():\n    assert collect('a', []) == ['a']\n",
        )

    submit = client.post(
        "/api/v1/reviews",
        headers=headers,
        data={"project_name": "celery-fix-app"},
        files=[("files", ("fix.zip", buf.getvalue(), "application/zip"))],
    )
    assert submit.status_code == 202
    review_id = submit.json()["data"]["review_id"]

    fixes = client.get(f"/api/v1/fixes?review_id={review_id}", headers=headers).json()["data"]
    assert len(fixes) >= 1
    fix_id = fixes[0]["id"]

    assert client.post(f"/api/v1/fixes/{fix_id}/approve", headers=headers).status_code == 200

    dispatched_calls: list[tuple] = []

    class _FakeAsyncResult:
        id = "celery-task-123"

    def fake_delay(*args):
        dispatched_calls.append(args)
        return _FakeAsyncResult()

    monkeypatch.setattr("backend.fixes.tasks._redis_broker_reachable", lambda: True)
    monkeypatch.setattr("backend.fixes.tasks.verify_fix_task.delay", fake_delay)

    verify_resp = client.post(
        f"/api/v1/fixes/{fix_id}/verify",
        headers=headers,
        json={"run_regression_suite": True},
    )
    assert verify_resp.status_code == 200
    vdata = verify_resp.json()["data"]
    assert vdata["execution_mode"] == "celery"
    assert vdata["queued"] is True
    assert vdata["task_id"] == "celery-task-123"
    assert dispatched_calls == [(fix_id, org_id, owner["user"]["id"], True)]


def test_celery_tasks_set_rls_org_context_before_executing(
    migrated_db_url: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from backend.db.models import (
        Organization,
        RepoProvider,
        Repository,
        Review,
        ReviewSourceType,
        ReviewStatus,
        SuggestedFix,
        User,
    )
    from backend.fixes.tasks import verify_fix_task
    from backend.reviews.tasks import run_python_review_task

    engine = create_engine(migrated_db_url, connect_args={"check_same_thread": False}, future=True)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    db = TestingSession()
    org = Organization(name="Task RLS Org", slug="task-rls-org")
    user = User(email="taskrls@sentinel.dev", full_name="Task RLS", password_hash="scrypt$16384$8$1$aa$bb")
    db.add_all([org, user])
    db.flush()

    repo = Repository(organization_id=org.id, provider=RepoProvider.UPLOAD, full_name="task-repo")
    db.add(repo)
    db.flush()

    review_id = uuid.uuid4()
    project_dir = get_settings().storage_path / str(org.id) / str(review_id)
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "mod.py").write_text("def f(x=[]):\n    return x\n", encoding="utf-8")
    (project_dir / "test_mod.py").write_text("from mod import f\ndef test_f():\n    assert f([]) == []\n", encoding="utf-8")

    review = Review(
        id=review_id,
        organization_id=org.id,
        repository_id=repo.id,
        triggered_by_user_id=user.id,
        source_type=ReviewSourceType.UPLOAD,
        status=ReviewStatus.QUEUED,
    )
    db.add(review)
    db.commit()
    db.close()

    rls_calls: list[uuid.UUID] = []

    def spy_set_rls(session, oid: uuid.UUID) -> None:
        rls_calls.append(oid)

    monkeypatch.setattr("backend.db.session.SessionLocal", TestingSession)
    monkeypatch.setattr("backend.reviews.tasks.set_rls_org_context", spy_set_rls)
    monkeypatch.setattr("backend.fixes.tasks.set_rls_org_context", spy_set_rls)

    rev_result = run_python_review_task(str(review_id), str(project_dir), str(org.id))
    assert rev_result["status"] == "completed"
    assert org.id in rls_calls

    db = TestingSession()
    fix = db.query(SuggestedFix).filter(SuggestedFix.organization_id == org.id).first()
    assert fix is not None
    fix.approved_by_user_id = user.id
    from datetime import UTC, datetime

    fix.approved_at = datetime.now(UTC)
    db.commit()
    fix_id = fix.id
    db.close()

    rls_calls.clear()
    monkeypatch.setattr(
        "engines.verification.sandbox_runner.shutil.which",
        lambda name: "/usr/bin/docker" if name == "docker" else None,
    )
    run_counter = {"n": 0}

    def fake_docker_run(cmd, **_kwargs):
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="27.4.0\n", stderr="")
        if cmd[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]", stderr="")
        if cmd[1] == "run":
            run_counter["n"] += 1
            if run_counter["n"] == 1:
                return subprocess.CompletedProcess(cmd, 1, stdout="1 failed in 0.08s\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="2 passed in 0.11s\n", stderr="")
        raise AssertionError(f"Unexpected docker command: {cmd}")

    monkeypatch.setattr("engines.verification.sandbox_runner.subprocess.run", fake_docker_run)
    fix_result = verify_fix_task(str(fix_id), str(org.id), str(user.id), True)
    assert fix_result["actually_verified"] is True
    assert fix_result["verification_status"] == "passed"
    assert org.id in rls_calls

    engine.dispose()


def test_active_review_rules_and_learnings_are_applied_end_to_end_in_reviews(
    client: TestClient,
) -> None:
    owner = _register(client, "rules_e2e@sentinel.dev", "Rules E2E Org")
    headers = {
        "Authorization": f"Bearer {owner['access_token']}",
        "X-Organization-ID": owner["organizations"][0]["id"],
    }

    # Create an active AST policy rule forbidding pickle.loads
    rule_resp = client.post(
        "/api/v1/rules",
        headers=headers,
        json={
            "name": "Block unsafe eval calls",
            "description": "Custom org AST policy blocking eval()",
            "rule_type": "ast_policy",
            "rule_payload": {"forbidden_calls": ["eval"], "category": "security"},
            "severity_override": "critical",
        },
    )
    assert rule_resp.status_code == 201

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("calc.py", "def run(expr):\n    return eval(expr)\n")

    rev1 = client.post(
        "/api/v1/reviews",
        headers=headers,
        data={"project_name": "rules-proj"},
        files=[("files", ("calc.zip", buf.getvalue(), "application/zip"))],
    )
    assert rev1.status_code == 202
    rev1_id = rev1.json()["data"]["review_id"]

    detail1 = client.get(f"/api/v1/reviews/{rev1_id}", headers=headers).json()["data"]
    assert detail1["token_usage"]["applied_rules_count"] == 1
    custom_finding = next(
        f for f in detail1["findings"] if "forbidden call 'eval'" in f["title"]
    )
    assert custom_finding["severity"] == "critical"

    # Second identical submission hits AnalysisCache
    rev_cached = client.post(
        "/api/v1/reviews",
        headers=headers,
        data={"project_name": "rules-proj"},
        files=[("files", ("calc.zip", buf.getvalue(), "application/zip"))],
    )
    assert rev_cached.status_code == 202
    rev_cached_detail = client.get(
        f"/api/v1/reviews/{rev_cached.json()['data']['review_id']}", headers=headers
    ).json()["data"]
    assert rev_cached_detail["token_usage"]["cache_hit"] is True

    # Submit false_positive feedback creating an active Learning
    fb = client.post(
        f"/api/v1/findings/{custom_finding['id']}/feedback",
        headers=headers,
        json={
            "action": "false_positive",
            "comment": "Intentional DSL evaluator in isolated sandbox",
            "create_learning": True,
        },
    )
    assert fb.status_code == 201

    # Third review on same repo applies the active Learning and invalidates cache
    rev2 = client.post(
        "/api/v1/reviews",
        headers=headers,
        data={"project_name": "rules-proj"},
        files=[("files", ("calc.zip", buf.getvalue(), "application/zip"))],
    )
    assert rev2.status_code == 202
    detail2 = client.get(
        f"/api/v1/reviews/{rev2.json()['data']['review_id']}", headers=headers
    ).json()["data"]
    assert detail2["token_usage"]["cache_hit"] is False
    assert detail2["token_usage"]["applied_learnings_count"] == 1
    assert not any("forbidden call 'eval'" in f["title"] for f in detail2["findings"])
