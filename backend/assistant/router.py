"""Contextual AI Developer Assistant endpoint with mandatory file/line citations."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.model_router.provider import ModelRouter
from ai.prompts.security import build_hardened_system_prompt, wrap_untrusted_code
from ai.retrieval.context_slicer import retrieve_relevant_context
from backend.authentication.dependencies import OrgContext, require_org_role
from backend.core.config import get_settings
from backend.core.errors import NotFoundError, success_response
from backend.core.rate_limit import enforce_chat_rate_limit
from backend.db.models import Evidence, Finding, OrgRole, Repository, Review, SuggestedFix
from backend.db.session import get_db

router = APIRouter(prefix="/assistant", tags=["assistant"])


class ChatHistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class AssistantChatRequest(BaseModel):
    repository_id: uuid.UUID | None = None
    review_id: uuid.UUID | None = None
    finding_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=4000)
    history: list[ChatHistoryMessage] = Field(default_factory=list)


def _resolve_target_review(
    db: Session,
    *,
    org_id: uuid.UUID,
    review_id: uuid.UUID | None,
    repository_id: uuid.UUID | None,
    finding_id: uuid.UUID | None,
) -> tuple[Review, Repository, Finding | None]:
    target_finding: Finding | None = None
    if finding_id is not None:
        target_finding = db.execute(
            select(Finding).where(Finding.id == finding_id, Finding.organization_id == org_id)
        ).scalar_one_or_none()
        if target_finding is None:
            raise NotFoundError("Finding not found.")
        review_id = target_finding.review_id

    if review_id is not None:
        row = db.execute(
            select(Review, Repository)
            .join(Repository, Review.repository_id == Repository.id)
            .where(Review.id == review_id, Review.organization_id == org_id)
        ).first()
        if row is None:
            raise NotFoundError("Review not found.")
        return row[0], row[1], target_finding

    if repository_id is not None:
        row = db.execute(
            select(Review, Repository)
            .join(Repository, Review.repository_id == Repository.id)
            .where(Review.repository_id == repository_id, Review.organization_id == org_id)
            .order_by(Review.started_at.desc())
            .limit(1)
        ).first()
        if row is None:
            raise NotFoundError("No reviews found for the requested repository.")
        return row[0], row[1], target_finding

    row = db.execute(
        select(Review, Repository)
        .join(Repository, Review.repository_id == Repository.id)
        .where(Review.organization_id == org_id)
        .order_by(Review.started_at.desc())
        .limit(1)
    ).first()
    if row is None:
        raise NotFoundError("No reviewed projects available yet. Upload a Python project first.")
    return row[0], row[1], target_finding


@router.post("/chat")
def assistant_chat(
    body: AssistantChatRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_role(OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    enforce_chat_rate_limit(request, user_id=str(ctx.user.id))
    review, repo, target_finding = _resolve_target_review(
        db,
        org_id=ctx.organization.id,
        review_id=body.review_id,
        repository_id=body.repository_id,
        finding_id=body.finding_id,
    )

    project_dir = get_settings().storage_path / str(ctx.organization.id) / str(review.id)
    if not project_dir.exists():
        raise NotFoundError("Source snapshot for this review is no longer available.")

    review_findings = (
        db.execute(
            select(Finding)
            .where(Finding.review_id == review.id, Finding.organization_id == ctx.organization.id)
            .order_by(Finding.code.asc())
        )
        .scalars()
        .all()
    )

    bundle = retrieve_relevant_context(
        project_dir=project_dir,
        query=body.message,
        target_file=target_finding.file_path if target_finding else None,
        target_line=target_finding.start_line if target_finding else None,
    )

    # Build grounded citation candidates from retrieved slices + findings
    citations: list[dict] = []
    if target_finding is not None:
        citations.append(
            {
                "file": target_finding.file_path,
                "start_line": target_finding.start_line,
                "end_line": target_finding.end_line,
                "symbol": target_finding.code,
                "reason": target_finding.title,
            }
        )
    for sl in bundle.slices[:4]:
        citations.append(
            {
                "file": sl.file_path,
                "start_line": sl.start_line,
                "end_line": sl.end_line,
                "symbol": sl.symbol,
                "reason": f"Retrieved code slice ({sl.start_line}–{sl.end_line})",
            }
        )

    files_for_prompt = {sl.file_path: sl.excerpt for sl in bundle.slices}
    router_instance = ModelRouter()
    mode = "deterministic_grounded"
    answer_text = ""

    if router_instance.is_llm_active and files_for_prompt:
        nonce, wrapped = wrap_untrusted_code(files_for_prompt)
        system_prompt = build_hardened_system_prompt(
            "You are the Sentinel AI Developer Assistant (Engine 09). Answer the developer's question "
            "using ONLY the provided source slices and verified findings. Never fabricate unseen file contents. "
            "Cite exact file paths and 1-based line numbers. Return JSON: "
            '{"answer": "...", "cited_locations": [{"file": "...", "start_line": 1, "end_line": 1, "reason": "..."}]}.',
            nonce,
        )
        finding_ctx = ""
        if target_finding is not None:
            finding_ctx = (
                f"Focused finding {target_finding.code} ({target_finding.severity.value}): "
                f"{target_finding.title} at {target_finding.file_path}:{target_finding.start_line}. "
                f"Description: {target_finding.description}\n"
            )
        else:
            top_f = [
                f"{f.code} [{f.severity.value}] {f.file_path}:{f.start_line} {f.title}"
                for f in review_findings[:8]
            ]
            finding_ctx = f"Review findings summary: {top_f}\n"

        hist_text = "\n".join(f"{m.role.upper()}: {m.content}" for m in body.history[-6:])
        user_prompt = (
            f"Repository: {repo.full_name} (Review {review.id})\n"
            f"Truncated: {bundle.truncated} (files: {bundle.truncated_files})\n"
            f"{finding_ctx}\n"
            f"Conversation history:\n{hist_text}\n\n"
            f"Developer question: {body.message}\n\n"
            f"{wrapped}"
        )
        llm_resp = router_instance.invoke_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            tier="reasoning",
            max_tokens=1000,
        )
        parsed = llm_resp.parsed_json or {}
        if isinstance(parsed.get("answer"), str) and parsed["answer"].strip():
            answer_text = parsed["answer"].strip()
            mode = f"llm:{llm_resp.provider}"
            raw_cites = parsed.get("cited_locations")
            if isinstance(raw_cites, list):
                valid_files = {sl.file_path: sl.total_lines for sl in bundle.slices}
                verified_llm_cites = []
                for c in raw_cites:
                    if not isinstance(c, dict):
                        continue
                    fp = str(c.get("file") or "")
                    st = int(c.get("start_line") or 1)
                    en = int(c.get("end_line") or st)
                    if fp in valid_files and 1 <= st <= valid_files[fp]:
                        verified_llm_cites.append(
                            {
                                "file": fp,
                                "start_line": st,
                                "end_line": min(valid_files[fp], max(st, en)),
                                "symbol": None,
                                "reason": str(c.get("reason") or "Referenced by assistant"),
                            }
                        )
                if verified_llm_cites:
                    citations = verified_llm_cites

    if not answer_text:
        # Deterministic grounded synthesis when LLM is disabled or unavailable
        parts: list[str] = [
            f"Grounded analysis for `{repo.full_name}` (Review `{review.id}`, quality score {review.quality_score}/100):"
        ]
        if target_finding is not None:
            ev_rows = (
                db.execute(
                    select(Evidence).where(
                        Evidence.finding_id == target_finding.id,
                        Evidence.organization_id == ctx.organization.id,
                    )
                )
                .scalars()
                .all()
            )
            fix_row = (
                db.execute(
                    select(SuggestedFix).where(
                        SuggestedFix.finding_id == target_finding.id,
                        SuggestedFix.organization_id == ctx.organization.id,
                    )
                )
                .scalars()
                .first()
            )
            parts.append(
                f"\n**{target_finding.code} — {target_finding.title}** "
                f"(`{target_finding.file_path}:{target_finding.start_line}–{target_finding.end_line}`):\n"
                f"- **Severity / Confidence:** `{target_finding.severity.value}` / `{int(target_finding.confidence * 100)}%` "
                f"(`{target_finding.verification_status.value}`)\n"
                f"- **Explanation:** {target_finding.description}\n"
                f"- **Impact:** {target_finding.impact}"
            )
            if ev_rows:
                parts.append("- **Evidence:** " + "; ".join(ev.summary for ev in ev_rows))
            if fix_row:
                parts.append(f"- **Suggested Fix:** {fix_row.explanation}")
        else:
            matched_findings = [
                f
                for f in review_findings
                if any(w in f.title.lower() or w in f.file_path.lower() for w in body.message.lower().split() if len(w) > 2)
            ] or review_findings[:5]
            if matched_findings:
                parts.append("\n**Relevant Findings:**")
                for f in matched_findings[:5]:
                    parts.append(
                        f"- `{f.code}` (`{f.severity.value}`) at `{f.file_path}:{f.start_line}`: {f.title} — {f.description}"
                    )
            else:
                parts.append("\nNo findings were triggered for this review.")

        if bundle.slices:
            top_slice = bundle.slices[0]
            parts.append(
                f"\n**Referenced Source (`{top_slice.file_path}:{top_slice.start_line}–{top_slice.end_line}`):**\n"
                f"Symbols indexed in snapshot: {len(bundle.symbols_index)}."
            )
        answer_text = "\n".join(parts)

    if bundle.truncated:
        answer_text += (
            f"\n\n> Note: Context was sliced/truncated for budget limits on: "
            f"{', '.join(bundle.truncated_files)}."
        )

    # Deduplicate citations cleanly
    unique_citations: list[dict] = []
    seen_cite_keys: set[tuple[str, int, int]] = set()
    for c in citations:
        ck = (c["file"], c["start_line"], c["end_line"])
        if ck not in seen_cite_keys:
            seen_cite_keys.add(ck)
            unique_citations.append(c)

    return success_response(
        {
            "review_id": str(review.id),
            "repository_name": repo.full_name,
            "mode": mode,
            "answer": answer_text,
            "citations": unique_citations,
            "truncated": bundle.truncated,
            "truncated_files": bundle.truncated_files,
            "symbols_count": len(bundle.symbols_index),
        }
    )
