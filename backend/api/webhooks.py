"""GitHub webhook receiver and approval-gated PR review publisher."""

import json
import re
import uuid
from pathlib import Path

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request, status
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from backend.authentication.dependencies import OrgContext, require_org_role
from backend.core.audit import record_audit_log
from backend.core.config import get_settings
from backend.core.errors import (
    BadRequestError,
    NotFoundError,
    ServiceUnavailableError,
    success_response,
)
from backend.db.models import (
    ChangedFile,
    Commit,
    Finding,
    OrgRole,
    PullRequest,
    PullRequestStatus,
    RepoProvider,
    Repository,
    Review,
    ReviewSourceType,
    ReviewStatus,
    SuggestedFix,
)
from backend.db.session import get_db, set_rls_org_context
from backend.reviews.tasks import dispatch_review_job
from integrations.github.client import GitHubClient
from integrations.github.publisher import publish_pr_review_to_github
from integrations.github.webhook import WebhookReplayGuard, verify_github_signature

router = APIRouter(tags=["github"])
_replay_guard = WebhookReplayGuard()


def get_github_client() -> GitHubClient:
    """Dependency providing configured GitHub REST API client."""
    return GitHubClient(token=get_settings().github_token)


class PublishGitHubRequest(BaseModel):
    approved_by_reviewer: bool = True


def _safe_write_pr_files(project_dir: Path, pr_files) -> list[Path]:
    project_dir.mkdir(parents=True, exist_ok=True)
    root = project_dir.resolve()
    written: list[Path] = []

    for pf in pr_files:
        if pf.content is None or not pf.filename.endswith(".py"):
            continue
        rel_norm = pf.filename.replace("\\", "/").strip("/")
        if not rel_norm or ".." in Path(rel_norm).parts or rel_norm.startswith("/"):
            continue
        target = (root / rel_norm).resolve()
        if not target.is_relative_to(root):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(pf.content, encoding="utf-8")
        written.append(target)
    return written


@router.post("/webhooks/github", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_github_event: str = Header(default="", alias="X-GitHub-Event"),
    x_github_delivery: str = Header(default="", alias="X-GitHub-Delivery"),
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    db: Session = Depends(get_db),
    gh_client: GitHubClient = Depends(get_github_client),
):
    settings = get_settings()
    raw_body = await request.body()
    verify_github_signature(raw_body, x_hub_signature_256, settings.github_webhook_secret)
    _replay_guard.check_and_mark(x_github_delivery)

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BadRequestError("Malformed JSON webhook payload.") from exc

    if x_github_event == "ping":
        return success_response({"pong": True, "zen": payload.get("zen")})

    repo_obj = payload.get("repository") or {}
    repo_full_name = str(repo_obj.get("full_name") or "").strip()
    if not repo_full_name:
        raise BadRequestError("Webhook payload missing repository.full_name.")

    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        resolved_org_id = db.execute(
            text("SELECT resolve_github_repository_org(:full_name)"),
            {"full_name": repo_full_name},
        ).scalar_one_or_none()
        if resolved_org_id is not None:
            set_rls_org_context(db, uuid.UUID(str(resolved_org_id)))

    repo = db.execute(
        select(Repository).where(
            Repository.provider == RepoProvider.GITHUB,
            Repository.full_name == repo_full_name,
            Repository.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if repo is None:
        return success_response(
            {
                "accepted": False,
                "ignored": True,
                "reason": f"Repository '{repo_full_name}' is not connected or active.",
            }
        )
    set_rls_org_context(db, repo.organization_id)

    pr_number: int | None = None
    pr_title = ""
    author_handle = "unknown"
    source_branch = "feature"
    target_branch = repo.default_branch
    head_sha = ""
    pr_status = PullRequestStatus.OPEN

    if x_github_event == "pull_request":
        action = str(payload.get("action") or "")
        if action not in {"opened", "synchronize", "reopened"}:
            return success_response({"accepted": False, "ignored": True, "action": action})
        pr_data = payload.get("pull_request") or {}
        pr_number = int(pr_data.get("number") or payload.get("number") or 0)
        pr_title = str(pr_data.get("title") or f"PR #{pr_number}")
        author_handle = str((pr_data.get("user") or {}).get("login") or "unknown")
        source_branch = str((pr_data.get("head") or {}).get("ref") or "feature")
        target_branch = str((pr_data.get("base") or {}).get("ref") or repo.default_branch)
        head_sha = str((pr_data.get("head") or {}).get("sha") or "")
    elif x_github_event == "issue_comment":
        action = str(payload.get("action") or "")
        if action and action != "created":
            return success_response({"accepted": False, "ignored": True, "action": action})

        comment = payload.get("comment") or {}
        if str((comment.get("user") or {}).get("type") or "").lower() == "bot":
            return success_response(
                {"accepted": False, "ignored": True, "reason": "Ignored bot comment."}
            )

        comment_body = str(comment.get("body") or "").lower()
        issue = payload.get("issue") or {}
        if not issue.get("pull_request") or not re.search(
            r"(?:@sentinel-ai|/sentinel)\s+review\b", comment_body
        ):
            return success_response({"accepted": False, "ignored": True})

        pr_number = int(issue.get("number") or 0)
        if not pr_number:
            raise BadRequestError("Webhook issue_comment payload missing pull request number.")

        try:
            pr_data = gh_client.get_pull_request(
                repo_full_name=repo_full_name,
                pr_number=pr_number,
            )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                f"Failed to retrieve pull request #{pr_number} metadata from GitHub."
            ) from exc

        head_obj = pr_data.get("head") or {}
        base_obj = pr_data.get("base") or {}
        head_sha = str(head_obj.get("sha") or "").strip()
        source_branch = str(head_obj.get("ref") or source_branch)
        target_branch = str(base_obj.get("ref") or target_branch)
        pr_title = str(pr_data.get("title") or issue.get("title") or f"PR #{pr_number}")
        author_handle = str(
            (pr_data.get("user") or {}).get("login")
            or (issue.get("user") or {}).get("login")
            or "unknown"
        )
        if pr_data.get("merged"):
            pr_status = PullRequestStatus.MERGED
        elif str(pr_data.get("state") or "").lower() == "closed":
            pr_status = PullRequestStatus.CLOSED
    else:
        return success_response({"accepted": False, "ignored": True, "event": x_github_event})

    if not pr_number or not head_sha:
        raise BadRequestError("Webhook pull_request payload missing number or head SHA.")

    pr = db.execute(
        select(PullRequest).where(
            PullRequest.repository_id == repo.id,
            PullRequest.pr_number == pr_number,
        )
    ).scalar_one_or_none()
    if pr is None:
        pr = PullRequest(
            repository_id=repo.id,
            organization_id=repo.organization_id,
            pr_number=pr_number,
            title=pr_title,
            author_handle=author_handle,
            source_branch=source_branch,
            target_branch=target_branch,
            head_sha=head_sha,
            status=pr_status,
        )
        db.add(pr)
        db.flush()
    else:
        pr.title = pr_title
        pr.head_sha = head_sha
        pr.status = pr_status

    commit = db.execute(
        select(Commit).where(Commit.repository_id == repo.id, Commit.sha == head_sha)
    ).scalar_one_or_none()
    if commit is None:
        commit = Commit(
            repository_id=repo.id,
            pull_request_id=pr.id,
            organization_id=repo.organization_id,
            sha=head_sha,
            message=pr_title,
            author_name=author_handle,
            author_email=f"{author_handle}@users.noreply.github.com",
        )
        db.add(commit)
        db.flush()

    pr_files = gh_client.list_pull_request_files(
        repo_full_name=repo_full_name,
        pr_number=pr_number,
        head_sha=head_sha,
    )

    review_uuid = uuid.uuid4()
    project_dir = settings.storage_path / str(repo.organization_id) / str(review_uuid)
    written_py = _safe_write_pr_files(project_dir, pr_files)
    if not written_py:
        return success_response(
            {
                "accepted": False,
                "ignored": True,
                "reason": "PR contains no analyzable Python (.py) changes.",
            }
        )

    review = Review(
        id=review_uuid,
        organization_id=repo.organization_id,
        repository_id=repo.id,
        pull_request_id=pr.id,
        source_type=ReviewSourceType.PR,
        status=ReviewStatus.QUEUED,
    )
    db.add(review)
    record_audit_log(
        db,
        organization_id=repo.organization_id,
        actor_user_id=None,
        action="webhook.github_pr",
        resource_type="review",
        resource_id=str(review.id),
        request=request,
        details={
            "delivery_id": x_github_delivery,
            "repository": repo_full_name,
            "pr_number": pr_number,
            "head_sha": head_sha,
            "python_files_fetched": len(written_py),
        },
    )
    db.commit()

    session_factory = sessionmaker(
        bind=db.get_bind(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    execution_mode = dispatch_review_job(
        review.id,
        project_dir,
        background_tasks,
        session_factory,
        organization_id=repo.organization_id,
    )

    return success_response(
        {
            "accepted": True,
            "review_id": str(review.id),
            "pull_request_number": pr_number,
            "execution_mode": execution_mode,
            "requires_approval_to_publish": True,
        }
    )


@router.post("/reviews/{review_id}/publish-github")
def publish_review_to_github(
    review_id: uuid.UUID,
    body: PublishGitHubRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.REVIEWER)),
    db: Session = Depends(get_db),
    gh_client: GitHubClient = Depends(get_github_client),
):
    if not body.approved_by_reviewer:
        raise BadRequestError(
            "Explicit reviewer approval (approved_by_reviewer=true) is required before publishing to GitHub."
        )

    row = db.execute(
        select(Review, Repository)
        .join(Repository, Review.repository_id == Repository.id)
        .where(Review.id == review_id, Review.organization_id == ctx.organization.id)
    ).first()
    if row is None:
        raise NotFoundError("Review not found.")
    review, repo = row

    if repo.provider != RepoProvider.GITHUB or review.pull_request_id is None:
        raise BadRequestError("This review is not associated with a GitHub pull request.")

    if not gh_client.token and gh_client.transport is None:
        raise ServiceUnavailableError(
            "GITHUB_TOKEN is not configured on this server; cannot publish PR comments."
        )

    pr = db.get(PullRequest, review.pull_request_id)
    if pr is None:
        raise NotFoundError("Associated pull request record not found.")

    findings = (
        db.execute(
            select(Finding)
            .where(Finding.review_id == review.id, Finding.organization_id == ctx.organization.id)
            .order_by(Finding.code.asc())
        )
        .scalars()
        .all()
    )
    fixes = (
        db.execute(
            select(SuggestedFix).where(
                SuggestedFix.organization_id == ctx.organization.id,
                SuggestedFix.finding_id.in_([f.id for f in findings]) if findings else False,
            )
        )
        .scalars()
        .all()
        if findings
        else []
    )
    fixes_map = {str(fx.finding_id): fx for fx in fixes}

    changed_paths = {
        cf.file_path
        for cf in db.execute(
            select(ChangedFile).where(
                ChangedFile.review_id == review.id,
                ChangedFile.organization_id == ctx.organization.id,
            )
        )
        .scalars()
        .all()
    }

    result = publish_pr_review_to_github(
        client=gh_client,
        repo_full_name=repo.full_name,
        pr_number=pr.pr_number,
        head_sha=pr.head_sha,
        review=review,
        findings=findings,
        fixes_by_finding_id=fixes_map,
        changed_file_paths=changed_paths,
    )

    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="github.review_published",
        resource_type="review",
        resource_id=str(review.id),
        request=request,
        details={"repository": repo.full_name, "pr_number": pr.pr_number, **result},
    )
    db.commit()
    return success_response({"repository": repo.full_name, "pr_number": pr.pr_number, **result})
