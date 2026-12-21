"""Integration tests for Stage 6 GitHub PR webhook, approval-gated publish, rules, and learnings."""

import base64
import hashlib
import hmac
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api.webhooks import get_github_client
from backend.core.config import get_settings
from integrations.github.client import GitHubClient


def _register(client: TestClient, email: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Stage6 Tester",
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return resp.json()["data"]


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_stage6_github_webhook_pr_publish_rules_and_learnings(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    webhook_secret = "test_github_webhook_secret_xyz"
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", webhook_secret)
    get_settings.cache_clear()

    posted_comments: list[dict] = []
    posted_reviews: list[dict] = []
    pr_py_source = (
        "import subprocess\n\n"
        "def run_cmd(cmd):\n"
        "    return subprocess.run(cmd, shell=True)\n"
    )
    pr_py_b64 = base64.b64encode(pr_py_source.encode()).decode()

    def gh_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/repos/acme/payments/pulls/7/files":
            return httpx.Response(
                200,
                json=[
                    {
                        "filename": "payments/runner.py",
                        "status": "modified",
                        "additions": 4,
                        "deletions": 0,
                        "patch": "@@ -1,4 +1,4 @@",
                    }
                ],
            )
        if request.method == "GET" and path == "/repos/acme/payments/contents/payments/runner.py":
            return httpx.Response(200, json={"content": pr_py_b64, "encoding": "base64"})
        if request.method == "GET" and path == "/repos/acme/payments/issues/7/comments":
            return httpx.Response(200, json=posted_comments)
        if request.method == "POST" and path == "/repos/acme/payments/issues/7/comments":
            body = json.loads(request.content.decode())
            posted_comments.append(body)
            return httpx.Response(201, json={"id": len(posted_comments), **body})
        if request.method == "POST" and path == "/repos/acme/payments/pulls/7/reviews":
            body = json.loads(request.content.decode())
            posted_reviews.append(body)
            return httpx.Response(200, json={"id": 500})
        return httpx.Response(404, json={"message": f"Unhandled {request.method} {path}"})

    client.app.dependency_overrides[get_github_client] = lambda: GitHubClient(
        token="ghs_mock_token",
        transport=httpx.MockTransport(gh_handler),
    )

    owner = _register(client, "owner6@sentinel.dev", "Stage6 Org")
    member = _register(client, "member6@sentinel.dev", "Member Org")
    org_id = owner["organizations"][0]["id"]
    owner_headers = {
        "Authorization": f"Bearer {owner['access_token']}",
        "X-Organization-ID": org_id,
    }
    member_headers = {
        "Authorization": f"Bearer {member['access_token']}",
        "X-Organization-ID": org_id,
    }

    assert (
        client.post(
            "/api/v1/organizations/current/members",
            headers=owner_headers,
            json={"email": "member6@sentinel.dev", "role": "member"},
        ).status_code
        == 201
    )

    # Connect GitHub repository
    connect_resp = client.post(
        "/api/v1/repositories/connect",
        headers=owner_headers,
        json={"provider": "github", "full_name": "acme/payments", "primary_language": "python"},
    )
    assert connect_resp.status_code == 201

    pr_payload = json.dumps(
        {
            "action": "opened",
            "repository": {"full_name": "acme/payments"},
            "pull_request": {
                "number": 7,
                "title": "Add subprocess command runner",
                "user": {"login": "octocat"},
                "head": {"ref": "feat/runner", "sha": "abc123def456"},
                "base": {"ref": "main"},
            },
        }
    ).encode()

    # 1. Invalid signature rejected
    bad_sig = client.post(
        "/api/v1/webhooks/github",
        content=pr_payload,
        headers={
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "deliv-100",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )
    assert bad_sig.status_code == 401

    # 2. Valid webhook triggers PR review without auto-publishing
    valid_sig = _sign(pr_payload, webhook_secret)
    ok_hook = client.post(
        "/api/v1/webhooks/github",
        content=pr_payload,
        headers={
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "deliv-101",
            "X-Hub-Signature-256": valid_sig,
        },
    )
    assert ok_hook.status_code == 202, ok_hook.text
    hook_data = ok_hook.json()["data"]
    assert hook_data["accepted"] is True
    assert hook_data["requires_approval_to_publish"] is True
    review_id = hook_data["review_id"]

    # Nothing published to GitHub before explicit reviewer approval!
    assert posted_comments == []
    assert posted_reviews == []

    # 3. Replay delivery ID rejected with 409
    replay = client.post(
        "/api/v1/webhooks/github",
        content=pr_payload,
        headers={
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "deliv-101",
            "X-Hub-Signature-256": valid_sig,
        },
    )
    assert replay.status_code == 409

    # Verify review completed with PR source_type and findings
    review_detail = client.get(f"/api/v1/reviews/{review_id}", headers=owner_headers).json()["data"]
    assert review_detail["source_type"] == "pr"
    assert review_detail["status"] == "completed"
    assert len(review_detail["findings"]) >= 1
    finding_id = review_detail["findings"][0]["id"]

    # 4. Publish requires Reviewer+ and explicit approval
    assert (
        client.post(
            f"/api/v1/reviews/{review_id}/publish-github",
            headers=member_headers,
            json={"approved_by_reviewer": True},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/reviews/{review_id}/publish-github",
            headers=owner_headers,
            json={"approved_by_reviewer": False},
        ).status_code
        == 400
    )

    pub_resp = client.post(
        f"/api/v1/reviews/{review_id}/publish-github",
        headers=owner_headers,
        json={"approved_by_reviewer": True},
    )
    assert pub_resp.status_code == 200, pub_resp.text
    assert pub_resp.json()["data"]["summary_posted"] is True
    assert pub_resp.json()["data"]["inline_published"] >= 1
    assert len(posted_comments) == 1
    assert len(posted_reviews) == 1

    # Re-publishing skips duplicate summary comment
    pub_again = client.post(
        f"/api/v1/reviews/{review_id}/publish-github",
        headers=owner_headers,
        json={"approved_by_reviewer": True},
    )
    assert pub_again.status_code == 200
    assert pub_again.json()["data"]["summary_posted"] is False

    # 5. Custom review rules & dismissal-driven learnings
    rule_resp = client.post(
        "/api/v1/rules",
        headers=owner_headers,
        json={
            "name": "Block shell=True",
            "description": "Reject subprocess shell=True in production payments repo",
            "rule_type": "quality_gate",
            "rule_payload": {"block_severity": "high"},
        },
    )
    assert rule_resp.status_code == 201
    rule_id = rule_resp.json()["data"]["id"]
    assert client.get("/api/v1/rules", headers=owner_headers).json()["data"][0]["name"] == "Block shell=True"
    assert (
        client.patch(
            f"/api/v1/rules/{rule_id}",
            headers=owner_headers,
            json={"is_enabled": False},
        ).json()["data"]["is_enabled"]
        is False
    )

    fb_resp = client.post(
        f"/api/v1/findings/{finding_id}/feedback",
        headers=owner_headers,
        json={
            "action": "false_positive",
            "comment": "Intentional CLI wrapper inside isolated test helper",
            "create_learning": True,
        },
    )
    assert fb_resp.status_code == 201
    assert fb_resp.json()["data"]["finding_status"] == "dismissed"
    learning_id = fb_resp.json()["data"]["learning"]["id"]

    learnings = client.get("/api/v1/learnings", headers=owner_headers).json()["data"]
    assert len(learnings) == 1
    assert (
        client.patch(
            f"/api/v1/learnings/{learning_id}",
            headers=owner_headers,
            json={"is_active": False},
        ).json()["data"]["is_active"]
        is False
    )

    # Audit trail verification
    audit_actions = {
        e["action"]
        for e in client.get("/api/v1/organizations/current/audit-logs", headers=owner_headers).json()["data"]
    }
    assert {
        "webhook.github_pr",
        "github.review_published",
        "rule.created",
        "finding.feedback_submitted",
    }.issubset(audit_actions)
