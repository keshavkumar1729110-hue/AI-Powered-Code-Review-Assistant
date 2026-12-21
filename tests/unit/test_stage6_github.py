"""Unit tests for Stage 6 GitHub webhook HMAC verification, replay guard, and idempotent publisher."""

import hashlib
import hmac
import json
import uuid

import httpx
import pytest

from backend.core.errors import AuthenticationError, ConflictError, ServiceUnavailableError
from backend.db.models import Finding, Review, Severity, SuggestedFix, VerificationStatus
from integrations.github.client import GitHubClient
from integrations.github.publisher import publish_pr_review_to_github
from integrations.github.webhook import WebhookReplayGuard, verify_github_signature


def test_github_hmac_signature_verification() -> None:
    secret = "whsec_test_secret_123456"
    body = b'{"action":"opened"}'
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    verify_github_signature(body, sig, secret)

    with pytest.raises(AuthenticationError):
        verify_github_signature(b'{"action":"tampered"}', sig, secret)

    with pytest.raises(AuthenticationError):
        verify_github_signature(body, None, secret)

    with pytest.raises(ServiceUnavailableError):
        verify_github_signature(body, sig, "")


def test_webhook_replay_guard_rejects_duplicates() -> None:
    guard = WebhookReplayGuard()
    delivery = f"deliv-{uuid.uuid4()}"
    guard.check_and_mark(delivery)
    with pytest.raises(ConflictError, match="Duplicate webhook delivery"):
        guard.check_and_mark(delivery)


def test_idempotent_github_publisher_skips_duplicates() -> None:
    posted_issue_comments: list[dict] = []
    posted_reviews: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/comments"):
            return httpx.Response(200, json=posted_issue_comments)
        if request.method == "POST" and request.url.path.endswith("/comments"):
            payload = json.loads(request.content.decode())
            posted_issue_comments.append(payload)
            return httpx.Response(201, json={"id": len(posted_issue_comments), **payload})
        if request.method == "POST" and request.url.path.endswith("/reviews"):
            payload = json.loads(request.content.decode())
            posted_reviews.append(payload)
            return httpx.Response(200, json={"id": 99})
        return httpx.Response(404, json={"message": "not found"})

    client = GitHubClient(token="ghs_test", transport=httpx.MockTransport(handler))
    rev_id = uuid.uuid4()
    review = Review(id=rev_id, quality_score=78.5)
    finding = Finding(
        id=uuid.uuid4(),
        code="FIND-001",
        engine_name="bandit",
        category="security",
        title="shell=True invocation",
        description="Command injection",
        impact="RCE",
        file_path="app.py",
        start_line=12,
        end_line=12,
        severity=Severity.HIGH,
        confidence=0.92,
        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
        fingerprint_hash="abcdef1234567890abcdef1234567890",
    )
    fix = SuggestedFix(
        finding_id=finding.id,
        diff_patch="--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-shell=True\n+shell=False\n",
        explanation="Disable shell",
    )

    first = publish_pr_review_to_github(
        client=client,
        repo_full_name="acme/app",
        pr_number=42,
        head_sha="deadbeef",
        review=review,
        findings=[finding],
        fixes_by_finding_id={str(finding.id): fix},
        changed_file_paths={"app.py"},
    )
    assert first == {"summary_posted": True, "inline_published": 1, "skipped_duplicates": 0}
    assert len(posted_issue_comments) == 1
    assert len(posted_reviews) == 1

    # Simulate existing summary + inline marker already present on PR comments
    posted_issue_comments.append({"body": "<!-- sentinel-finding:abcdef1234567890 -->"})
    second = publish_pr_review_to_github(
        client=client,
        repo_full_name="acme/app",
        pr_number=42,
        head_sha="deadbeef",
        review=review,
        findings=[finding],
        fixes_by_finding_id={str(finding.id): fix},
        changed_file_paths={"app.py"},
    )
    assert second == {"summary_posted": False, "inline_published": 0, "skipped_duplicates": 1}
    assert len(posted_reviews) == 1
