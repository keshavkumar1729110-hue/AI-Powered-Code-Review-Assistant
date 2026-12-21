"""Integration tests covering the full 5-role x 28-endpoint RBAC matrix and cross-org isolation."""

import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.api.webhooks import get_github_client
from backend.core.config import get_settings
from backend.db.models import (
    ChangedFile,
    Finding,
    FindingStatus,
    FixVerificationStatus,
    Learning,
    LearningScope,
    PullRequest,
    RepoProvider,
    Repository,
    Review,
    ReviewRule,
    ReviewSourceType,
    ReviewStatus,
    RuleType,
    Severity,
    SuggestedFix,
    VerificationStatus,
)
from backend.fixes import router as fixes_router
from backend.reviews import router as reviews_router
from engines.testing.fix_generator import ProposedFixCandidate
from integrations.github.client import GitHubClient


def _register(client: TestClient, email: str, full_name: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def _headers(token: str, org_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Organization-ID": org_id}


def _mock_github_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/comments"):
            return httpx.Response(200, json=[])
        if request.method == "POST" and request.url.path.endswith("/comments"):
            return httpx.Response(201, json={"id": 101, "body": "ok"})
        if request.method == "POST" and request.url.path.endswith("/reviews"):
            return httpx.Response(200, json={"id": 202, "state": "COMMENTED"})
        return httpx.Response(200, json={"id": 1})

    return httpx.MockTransport(handler)


def _create_fix(db: Session, *, org_id: uuid.UUID, finding_id: uuid.UUID, approved: bool = False) -> SuggestedFix:
    from datetime import UTC, datetime

    fix = SuggestedFix(
        finding_id=finding_id,
        organization_id=org_id,
        diff_patch="--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n",
        explanation="Replace risky value.",
        generated_test_code="def test_ok():\n    assert True\n",
        verification_status=FixVerificationStatus.PENDING,
        approved_at=datetime.now(UTC) if approved else None,
    )
    db.add(fix)
    db.commit()
    db.refresh(fix)
    return fix


def test_full_5_role_28_endpoint_rbac_matrix_and_cross_org_isolation(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Stub heavy external/background operations so all 28 endpoints run deterministically offline.
    monkeypatch.setattr(
        reviews_router,
        "dispatch_review_job",
        lambda *_args, **_kwargs: "inline_mocked",
    )
    monkeypatch.setattr(
        fixes_router,
        "generate_fix_for_finding",
        lambda finding, project_dir: ProposedFixCandidate(
            diff_patch="--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n",
            explanation="Deterministic mocked fix.",
            generated_test_code="def test_fix():\n    assert True\n",
            target_file=finding.file_path,
        ),
    )

    def _mock_dispatch_verification(*, fix, finding, **_kwargs):
        return ("inline_mocked", None, False, fix, finding, [])

    monkeypatch.setattr(
        fixes_router,
        "dispatch_fix_verification",
        _mock_dispatch_verification,
    )

    client.app.dependency_overrides[get_github_client] = lambda: GitHubClient(
        token="test-gh-token",
        transport=_mock_github_transport(),
    )

    try:
        # 1. Seed Org A owner + 4 other roles, plus Org B outsider.
        owner = _register(client, "owner@rbac-a.dev", "Owner A", "RBAC Org A")
        org_a_id = owner["organizations"][0]["id"]
        org_a_uuid = uuid.UUID(org_a_id)
        owner_hdr = _headers(owner["access_token"], org_a_id)

        role_users: dict[str, dict] = {"owner": owner}
        for role_name in ("admin", "reviewer", "member", "viewer"):
            u = _register(
                client,
                f"{role_name}@rbac-a.dev",
                f"{role_name.title()} A",
                f"Personal {role_name.title()}",
            )
            add_resp = client.post(
                "/api/v1/organizations/current/members",
                headers=owner_hdr,
                json={"email": f"{role_name}@rbac-a.dev", "role": role_name},
            )
            assert add_resp.status_code == 201, add_resp.text
            role_users[role_name] = u

        outsider = _register(client, "outsider@rbac-b.dev", "Outsider B", "RBAC Org B")
        outsider_hdr = _headers(outsider["access_token"], org_a_id)

        # Fresh candidate emails for POST /organizations/current/members allowed checks.
        invite_candidates = {}
        for privileged_role in ("admin", "owner"):
            email = f"invite-by-{privileged_role}@rbac-a.dev"
            _register(client, email, f"Invite {privileged_role}", f"Invite Org {privileged_role}")
            invite_candidates[privileged_role] = email

        # 2. Seed Org A repository, PR, completed review, source snapshot, finding, fix, rule, learning.
        repo = Repository(
            organization_id=org_a_uuid,
            provider=RepoProvider.GITHUB,
            full_name="rbac-org/sample-service",
            default_branch="main",
            primary_language="python",
            is_active=True,
        )
        db_session.add(repo)
        db_session.flush()

        pr = PullRequest(
            repository_id=repo.id,
            organization_id=org_a_uuid,
            pr_number=7,
            title="Test PR",
            author_handle="owner",
            source_branch="feat/rbac",
            target_branch="main",
            head_sha="abc123def456",
        )
        db_session.add(pr)
        db_session.flush()

        review = Review(
            organization_id=org_a_uuid,
            repository_id=repo.id,
            pull_request_id=pr.id,
            triggered_by_user_id=uuid.UUID(owner["user"]["id"]),
            source_type=ReviewSourceType.PR,
            status=ReviewStatus.COMPLETED,
            quality_score=88,
            latency_ms=120,
        )
        db_session.add(review)
        db_session.flush()

        db_session.add(
            ChangedFile(
                review_id=review.id,
                organization_id=org_a_uuid,
                file_path="app.py",
                language="python",
                additions=2,
                patch_hash="deadbeef",
            )
        )

        finding = Finding(
            review_id=review.id,
            repository_id=repo.id,
            organization_id=org_a_uuid,
            code="FIND-001",
            engine_name="bug_detection",
            category="logic_error",
            title="Sample finding",
            severity=Severity.HIGH,
            confidence=0.9,
            verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
            file_path="app.py",
            start_line=1,
            end_line=2,
            description="Sample description.",
            impact="Sample impact.",
            fingerprint_hash="fp-rbac-001",
            status=FindingStatus.OPEN,
        )
        db_session.add(finding)
        db_session.flush()

        rule = ReviewRule(
            organization_id=org_a_uuid,
            repository_id=repo.id,
            name="Initial Rule",
            description="Rule description",
            rule_type=RuleType.AST_POLICY,
            rule_payload={},
            is_enabled=True,
        )
        db_session.add(rule)

        learning = Learning(
            organization_id=org_a_uuid,
            repository_id=repo.id,
            pattern_summary="Sample learning",
            rule_guidance="Avoid risky pattern",
            scope=LearningScope.REPO,
            is_active=True,
        )
        db_session.add(learning)
        db_session.commit()
        db_session.refresh(repo)
        db_session.refresh(review)
        db_session.refresh(finding)
        db_session.refresh(rule)
        db_session.refresh(learning)

        read_fix = _create_fix(db_session, org_id=org_a_uuid, finding_id=finding.id, approved=False)

        # Write real source snapshot on disk so visualizer, files, assistant chat, and fixes work.
        snapshot_dir = get_settings().storage_path / str(org_a_uuid) / str(review.id)
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        (snapshot_dir / "app.py").write_text(
            "def compute(x: int) -> int:\n    return x + 1\n",
            encoding="utf-8",
        )

        # 3. Verify all 14 read-only GET endpoints allow ALL 5 roles (including viewer) and block outsider.
        read_endpoints = [
            "/api/v1/analytics/overview",
            "/api/v1/organizations/current/members",
            "/api/v1/findings",
            f"/api/v1/findings/{finding.id}",
            "/api/v1/fixes",
            f"/api/v1/fixes/{read_fix.id}/verification-status",
            "/api/v1/repositories",
            "/api/v1/reviews",
            f"/api/v1/reviews/{review.id}",
            f"/api/v1/reviews/{review.id}/export?format=markdown",
            "/api/v1/rules",
            "/api/v1/learnings",
            f"/api/v1/reviews/{review.id}/visualizer",
            f"/api/v1/reviews/{review.id}/files?path=app.py",
        ]
        assert len(read_endpoints) == 14

        for endpoint in read_endpoints:
            for role_name, user_data in role_users.items():
                resp = client.get(endpoint, headers=_headers(user_data["access_token"], org_a_id))
                assert resp.status_code == 200, (
                    f"READ {endpoint} failed for role={role_name}: {resp.status_code} {resp.text}"
                )
            cross_resp = client.get(endpoint, headers=outsider_hdr)
            assert cross_resp.status_code == 403, (
                f"Cross-org READ {endpoint} expected 403, got {cross_resp.status_code}"
            )

        # 4. Verify all 14 protected (MEMBER+ / REVIEWER+ / ADMIN+) endpoints across all 5 roles + outsider.
        role_rank = {"viewer": 1, "member": 2, "reviewer": 3, "admin": 4, "owner": 5}

        def _invoke(endpoint_key: str, role_name: str, hdr: dict[str, str]):
            if endpoint_key == "POST /reviews":
                return client.post(
                    "/api/v1/reviews",
                    headers=hdr,
                    files={"files": ("sample.py", b"def ok():\n    return 1\n", "text/x-python")},
                    data={"project_name": f"proj-{role_name}"},
                )
            if endpoint_key == "POST /assistant/chat":
                return client.post(
                    "/api/v1/assistant/chat",
                    headers=hdr,
                    json={"review_id": str(review.id), "message": "Explain app.py"},
                )
            if endpoint_key == "POST /findings/{id}/feedback":
                return client.post(
                    f"/api/v1/findings/{finding.id}/feedback",
                    headers=hdr,
                    json={"action": "helpful", "comment": f"feedback-{role_name}"},
                )
            if endpoint_key == "POST /findings/{id}/fixes":
                return client.post(f"/api/v1/findings/{finding.id}/fixes", headers=hdr)
            if endpoint_key == "POST /fixes/{id}/approve":
                fx = (
                    _create_fix(db_session, org_id=org_a_uuid, finding_id=finding.id)
                    if role_rank.get(role_name, 0) >= 3
                    else read_fix
                )
                return client.post(f"/api/v1/fixes/{fx.id}/approve", headers=hdr)
            if endpoint_key == "POST /fixes/{id}/reject":
                fx = (
                    _create_fix(db_session, org_id=org_a_uuid, finding_id=finding.id)
                    if role_rank.get(role_name, 0) >= 3
                    else read_fix
                )
                return client.post(
                    f"/api/v1/fixes/{fx.id}/reject",
                    headers=hdr,
                    json={"reason": f"reject-{role_name}"},
                )
            if endpoint_key == "POST /fixes/{id}/verify":
                fx = (
                    _create_fix(db_session, org_id=org_a_uuid, finding_id=finding.id, approved=True)
                    if role_rank.get(role_name, 0) >= 3
                    else read_fix
                )
                return client.post(
                    f"/api/v1/fixes/{fx.id}/verify",
                    headers=hdr,
                    json={"run_regression_suite": False},
                )
            if endpoint_key == "POST /reviews/{id}/publish-github":
                return client.post(
                    f"/api/v1/reviews/{review.id}/publish-github",
                    headers=hdr,
                    json={"approved_by_reviewer": True},
                )
            if endpoint_key == "POST /repositories/connect":
                return client.post(
                    "/api/v1/repositories/connect",
                    headers=hdr,
                    json={"provider": "upload", "full_name": f"repo-by-{role_name}"},
                )
            if endpoint_key == "POST /rules":
                return client.post(
                    "/api/v1/rules",
                    headers=hdr,
                    json={
                        "name": f"Rule {role_name}",
                        "description": "Custom policy check",
                        "rule_type": "ast_policy",
                        "rule_payload": {},
                    },
                )
            if endpoint_key == "PATCH /rules/{id}":
                return client.patch(
                    f"/api/v1/rules/{rule.id}",
                    headers=hdr,
                    json={"is_enabled": True},
                )
            if endpoint_key == "PATCH /learnings/{id}":
                return client.patch(
                    f"/api/v1/learnings/{learning.id}",
                    headers=hdr,
                    json={"is_active": True},
                )
            if endpoint_key == "POST /organizations/current/members":
                target_email = invite_candidates.get(role_name, "nonexistent@rbac-a.dev")
                return client.post(
                    "/api/v1/organizations/current/members",
                    headers=hdr,
                    json={"email": target_email, "role": "viewer"},
                )
            if endpoint_key == "GET /organizations/current/audit-logs":
                return client.get("/api/v1/organizations/current/audit-logs", headers=hdr)
            raise AssertionError(f"Unknown endpoint key: {endpoint_key}")

        protected_matrix: dict[str, tuple[str, set[int]]] = {
            "POST /reviews": ("member", {202}),
            "POST /assistant/chat": ("member", {200}),
            "POST /findings/{id}/feedback": ("member", {201}),
            "POST /findings/{id}/fixes": ("reviewer", {201}),
            "POST /fixes/{id}/approve": ("reviewer", {200}),
            "POST /fixes/{id}/reject": ("reviewer", {200}),
            "POST /fixes/{id}/verify": ("reviewer", {200}),
            "POST /reviews/{id}/publish-github": ("reviewer", {200}),
            "POST /repositories/connect": ("admin", {201}),
            "POST /rules": ("admin", {201}),
            "PATCH /rules/{id}": ("admin", {200}),
            "PATCH /learnings/{id}": ("admin", {200}),
            "POST /organizations/current/members": ("admin", {201}),
            "GET /organizations/current/audit-logs": ("admin", {200}),
        }
        assert len(protected_matrix) == 14

        for endpoint_key, (min_role, allowed_statuses) in protected_matrix.items():
            for role_name, user_data in role_users.items():
                resp = _invoke(
                    endpoint_key,
                    role_name,
                    _headers(user_data["access_token"], org_a_id),
                )
                if role_rank[role_name] < role_rank[min_role]:
                    assert resp.status_code == 403, (
                        f"{endpoint_key} should deny role={role_name} (min={min_role}), "
                        f"got {resp.status_code}: {resp.text}"
                    )
                else:
                    assert resp.status_code in allowed_statuses, (
                        f"{endpoint_key} should allow role={role_name} (min={min_role}), "
                        f"got {resp.status_code}: {resp.text}"
                    )

            cross_resp = _invoke(endpoint_key, "outsider", outsider_hdr)
            assert cross_resp.status_code == 403, (
                f"Cross-org {endpoint_key} expected 403, got {cross_resp.status_code}: {cross_resp.text}"
            )
    finally:
        client.app.dependency_overrides.pop(get_github_client, None)
