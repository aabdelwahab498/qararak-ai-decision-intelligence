from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    ForbiddenError,
    NotFoundError,
    ReviewConflictError,
    SeparationOfDutiesViolation,
    ValidationError,
)
from app.models.analysis import Analysis, AnalysisStatus
from app.models.audit import AuditEvent
from app.models.review import HumanReview, ReviewDecision
from app.models.user import User, UserRole
from app.schemas.review import AuditEventResponse, ListAuditEventsResponse, SubmitReviewRequest


_FORBIDDEN_AUDIT_DETAIL_KEYS = {
    "lifecycleresult",
    "lifecycle_result",
    "password",
    "hashed_password",
    "token",
    "token_hash",
    "secret",
    "cookie",
    "authorization",
    "api_key",
    "apikey",
    "credentials",
    "private_key",
    "stageresults",
    "stage_results",
    "agentoutputs",
    "agent_outputs",
}


def verify_analysis_governance_read_access(analysis: Analysis, current_user: User) -> None:
    """
    Enforces the shared, server-side analysis visibility and read-access policy
    consistent with SECURITY_MODEL.md Section 2.1 across analysis detail, listing,
    results, review history, and audit history inspection:
    - administrator: Full access across all analyses.
    - analyst: Permitted for own analyses only (analysis.author_id == current_user.id).
    - reviewer: Permitted for submitted/orchestrated/reviewable analyses
      (status != 'draft' or version > 1 when returned via changes_requested, or own analyses).
      Reviewers are NOT permitted to inspect another analyst's unsubmitted initial draft.
    - Other roles: Rejected with 403 ForbiddenError (FORBIDDEN_ROLE).
    """
    allowed_roles = {
        UserRole.ANALYST.value,
        UserRole.REVIEWER.value,
        UserRole.ADMINISTRATOR.value,
    }
    if current_user.role not in allowed_roles:
        raise ForbiddenError(
            f"Role '{current_user.role}' is not permitted to access analysis records.",
            code="FORBIDDEN_ROLE",
            details={"requiredRoles": sorted(allowed_roles), "currentRole": current_user.role},
        )

    if current_user.role == UserRole.ANALYST.value and analysis.author_id != current_user.id:
        raise ForbiddenError(
            "Object-level authorization denied: Analysts may only access records for analyses they authored.",
            details={
                "analysisId": analysis.id,
                "authorId": analysis.author_id,
                "userId": current_user.id,
            },
        )

    if (
        current_user.role == UserRole.REVIEWER.value
        and analysis.author_id != current_user.id
        and analysis.status == AnalysisStatus.DRAFT.value
        and (analysis.version or 1) <= 1
    ):
        raise ForbiddenError(
            "Object-level authorization denied: Reviewers may only access submitted analyses, not private unsubmitted drafts.",
            details={
                "analysisId": analysis.id,
                "status": analysis.status,
                "version": analysis.version,
            },
        )


verify_analysis_read_access = verify_analysis_governance_read_access



async def submit_review_transactional(
    analysis_id: str,
    req: SubmitReviewRequest,
    reviewer: User,
    db: AsyncSession,
) -> HumanReview:
    """
    Submits a human review with:
    1. Separation of duties: The analysis author cannot approve or review their own analysis.
    2. Concurrency control: Row-level pessimistic locking (SELECT ... FOR UPDATE) prevents race conditions.
    3. Conflict detection: Returns HTTP 409 ReviewConflictError if analysis is already finalized.
    4. Append-only review record and audit event.
    """
    decision_norm = req.decision.lower()
    if decision_norm not in ("approved", "rejected", "changes_requested"):
        raise ValidationError(
            f"Invalid review decision '{req.decision}'. Allowed decisions: 'approved', 'rejected', 'changes_requested'."
        )

    # 1. Acquire row-level lock on the target analysis
    stmt = (
        select(Analysis)
        .where(Analysis.id == analysis_id)
        .with_for_update()
    )
    result = await db.execute(stmt)
    analysis = result.scalars().first()

    if not analysis:
        raise NotFoundError("Analysis", analysis_id)

    # 2. Separation of Duties enforcement: Author CANNOT review own analysis
    if analysis.author_id == reviewer.id:
        audit_violation = AuditEvent(
            event_type="SEPARATION_OF_DUTIES_VIOLATION",
            actor_id=reviewer.id,
            target_id=analysis_id,
            details={
                "reason": "Author attempted self-review",
                "authorId": analysis.author_id,
                "attemptedDecision": decision_norm
            },
            created_at=datetime.now(timezone.utc)
        )
        db.add(audit_violation)
        await db.commit()
        raise SeparationOfDutiesViolation(author_id=analysis.author_id, analysis_id=analysis_id)

    # 3. Concurrency / State validation
    if analysis.status != AnalysisStatus.AWAITING_REVIEW.value:
        audit_conflict = AuditEvent(
            event_type="REVIEW_CONFLICT_DETECTED",
            actor_id=reviewer.id,
            target_id=analysis_id,
            details={
                "attemptedDecision": decision_norm,
                "existingStatus": analysis.status
            },
            created_at=datetime.now(timezone.utc)
        )
        db.add(audit_conflict)
        await db.commit()
        raise ReviewConflictError(analysis_id=analysis_id, current_status=analysis.status)

    # 3b. Quality Assurance Gate Enforcement: Prevent bypassing failed QA checks
    if decision_norm == "approved":
        stmt_qa = (
            select(AuditEvent)
            .where(
                AuditEvent.target_id == analysis_id,
                AuditEvent.event_type == "QA_GATE_REJECTED",
            )
            .order_by(AuditEvent.created_at.desc())
        )
        res_qa = await db.execute(stmt_qa)
        latest_rejection = res_qa.scalars().first()

        if latest_rejection:
            stmt_verified = (
                select(AuditEvent)
                .where(
                    AuditEvent.target_id == analysis_id,
                    AuditEvent.event_type == "QA_GATE_VERIFIED",
                    AuditEvent.created_at > latest_rejection.created_at,
                )
            )
            res_verified = await db.execute(stmt_verified)
            if not res_verified.scalars().first():
                audit_qa_bypass = AuditEvent(
                    event_type="QA_BYPASS_ATTEMPT_BLOCKED",
                    actor_id=reviewer.id,
                    target_id=analysis_id,
                    details={
                        "reason": "Approval blocked: Analysis has unresolved Quality Assurance blocking errors.",
                        "blockingErrors": latest_rejection.details.get("blockingErrors", []),
                    },
                    created_at=datetime.now(timezone.utc),
                )
                db.add(audit_qa_bypass)
                await db.commit()
                raise ValidationError(
                    "Cannot approve analysis with unresolved quality assurance blocking errors. "
                    "Defects must be remediated and re-audited before human authorization.",
                    details={
                        "qaStatus": "failed",
                        "blockingErrors": latest_rejection.details.get("blockingErrors", []),
                    },
                )

    now = datetime.now(timezone.utc)
    comment_text = req.get_comment()

    # 4. Determine state transition
    # Provisional baseline:
    # - "approved" -> "reviewed"
    # - "rejected" -> "reviewed" (with negative outcome)
    # - "changes_requested" -> "draft" (re-opened for author)
    if decision_norm in ("approved", "rejected"):
        new_status = AnalysisStatus.REVIEWED.value
    else:
        new_status = AnalysisStatus.DRAFT.value

    new_version = analysis.version + 1
    analysis.status = new_status
    analysis.version = new_version
    analysis.updated_at = now

    # 5. Append-only review history
    review_record = HumanReview(
        analysis_id=analysis_id,
        reviewer_id=reviewer.id,
        reviewer_name=reviewer.display_name,
        decision=decision_norm,
        comment=comment_text,
        reviewed_at=now,
    )
    db.add(review_record)

    # 6. Append-only audit trail
    audit_finalized = AuditEvent(
        event_type="REVIEW_FINALIZED",
        actor_id=reviewer.id,
        target_id=analysis_id,
        details={
            "decision": decision_norm,
            "previousStatus": AnalysisStatus.AWAITING_REVIEW.value,
            "newStatus": new_status,
            "version": new_version,
            "reviewerName": reviewer.display_name,
        },
        created_at=now,
    )
    db.add(audit_finalized)

    # Atomically commit all changes
    await db.commit()
    await db.refresh(review_record)

    return review_record


async def list_reviews_for_analysis(
    analysis_id: str,
    db: AsyncSession,
    current_user: Optional[User] = None,
) -> List[HumanReview]:
    """Retrieves all historical human review decisions for an analysis in chronological order."""
    stmt_check = select(Analysis).where(Analysis.id == analysis_id)
    res_check = await db.execute(stmt_check)
    analysis = res_check.scalars().first()
    if not analysis:
        raise NotFoundError("Analysis", analysis_id)

    if current_user is not None:
        verify_analysis_governance_read_access(analysis, current_user)

    stmt = (
        select(HumanReview)
        .where(HumanReview.analysis_id == analysis_id)
        .order_by(HumanReview.reviewed_at.asc(), HumanReview.id.asc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


def _sanitize_audit_value(val: Any) -> Any:
    """Recursively strips oversized or forbidden nested fields while preserving scalar audit evidence."""
    if isinstance(val, str):
        return val[:297] + "..." if len(val) > 300 else val
    if isinstance(val, (int, float, bool)) or val is None:
        return val
    if isinstance(val, list):
        sanitized_list: List[Any] = []
        for item in val[:10]:
            if isinstance(item, dict):
                clean_item = {
                    str(k): _sanitize_audit_value(v)
                    for k, v in item.items()
                    if str(k).lower() not in _FORBIDDEN_AUDIT_DETAIL_KEYS
                }
                sanitized_list.append(clean_item)
            else:
                sanitized_list.append(_sanitize_audit_value(item))
        return sanitized_list
    if isinstance(val, dict):
        return {
            str(k): _sanitize_audit_value(v)
            for k, v in list(val.items())[:15]
            if str(k).lower() not in _FORBIDDEN_AUDIT_DETAIL_KEYS
        }
    return str(val)[:200]


def _build_audit_event_summary_and_details(
    event_type: str,
    raw_details: Any,
) -> Tuple[str, Dict[str, Any]]:
    """
    Constructs a concise human-readable governance summary and a sanitized details dictionary.
    Guarantees that full 'lifecycleResult' blobs and secrets are never included.
    """
    details_dict = raw_details if isinstance(raw_details, dict) else {}
    sanitized_details: Dict[str, Any] = {}
    for k, v in details_dict.items():
        if str(k).lower() in _FORBIDDEN_AUDIT_DETAIL_KEYS:
            continue
        sanitized_details[str(k)] = _sanitize_audit_value(v)

    ev = (event_type or "").upper()
    if ev == "ANALYSIS_CREATED":
        title = sanitized_details.get("title") or "Untitled"
        summary = f"Analysis draft created ('{title}')"
    elif ev == "ANALYSIS_SUBMITTED":
        summary = "Analysis submitted and queued for human review"
    elif ev == "ANALYSIS_SUBMISSION_ORCHESTRATED":
        corr = sanitized_details.get("correlationId") or "N/A"
        summary = f"Multi-agent orchestration workflow dispatched (correlation: {corr})"
    elif ev == "AGENT_EXECUTED":
        ag_id = sanitized_details.get("agentId") or "agent"
        task_id = sanitized_details.get("taskId") or "stage"
        st = sanitized_details.get("status") or "completed"
        summary = f"Agent '{ag_id}' completed stage '{task_id}' with status '{st}'"
    elif ev == "QA_GATE_VERIFIED":
        qa_st = sanitized_details.get("qaStatus") or "passed"
        rec_alt = sanitized_details.get("recommendedAlternative")
        alt_suffix = f" — recommended: {rec_alt}" if rec_alt else ""
        summary = f"Consistency QA gate verified ({qa_st}){alt_suffix}"
    elif ev == "QA_GATE_REJECTED":
        err_cnt = sanitized_details.get("blockingErrorsCount", 0)
        summary = f"Consistency QA gate rejected ({err_cnt} blocking error(s)) — approval blocked"
    elif ev == "REVIEW_FINALIZED":
        dec = sanitized_details.get("decision") or "reviewed"
        rev_name = sanitized_details.get("reviewerName") or "Reviewer"
        new_st = sanitized_details.get("newStatus") or "reviewed"
        summary = f"Human review finalized by {rev_name}: decision '{dec}' (status -> '{new_st}')"
    elif ev == "SEPARATION_OF_DUTIES_VIOLATION":
        summary = "Governance safeguard triggered: Author self-review attempt blocked (Separation of Duties)"
    elif ev == "QA_BYPASS_ATTEMPT_BLOCKED":
        summary = "Governance safeguard triggered: Attempt to approve analysis with failed QA gate blocked"
    elif ev == "REVIEW_CONFLICT_DETECTED":
        existing_st = sanitized_details.get("existingStatus") or "unknown"
        summary = f"Governance safeguard triggered: Duplicate or conflicting review submission blocked on status '{existing_st}'"
    else:
        summary = f"Governance audit event recorded: {event_type}"

    return summary, sanitized_details


async def list_audit_events_for_analysis(
    analysis_id: str,
    current_user: User,
    db: AsyncSession,
    page: Optional[int] = None,
    page_size: Optional[int] = None,
    skip: Optional[int] = None,
    limit: Optional[int] = None,
) -> ListAuditEventsResponse:
    """
    Retrieves paginated, sanitized audit events for an analysis.
    Enforces role restrictions and object-level ownership/visibility rules.
    """
    stmt_anl = select(Analysis).where(Analysis.id == analysis_id)
    analysis = (await db.execute(stmt_anl)).scalars().first()
    if not analysis:
        raise NotFoundError("Analysis", analysis_id)

    verify_analysis_governance_read_access(analysis, current_user)

    count_stmt = select(func.count(AuditEvent.id)).where(AuditEvent.target_id == analysis_id)
    total = (await db.execute(count_stmt)).scalar_one()

    if skip is not None or limit is not None:
        offset_val = max(0, skip if skip is not None else 0)
        limit_val = min(100, max(1, limit if limit is not None else 20))
        resolved_page = (offset_val // limit_val) + 1
        resolved_page_size = limit_val
    else:
        resolved_page = page if page is not None and page >= 1 else 1
        resolved_page_size = min(100, max(1, page_size if page_size is not None and page_size >= 1 else 20))
        offset_val = (resolved_page - 1) * resolved_page_size
        limit_val = resolved_page_size

    stmt = (
        select(AuditEvent)
        .where(AuditEvent.target_id == analysis_id)
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        .offset(offset_val)
        .limit(limit_val)
    )
    events = list((await db.execute(stmt)).scalars().all())

    items: List[AuditEventResponse] = []
    for ev in events:
        summary, clean_details = _build_audit_event_summary_and_details(ev.event_type, ev.details)
        items.append(
            AuditEventResponse(
                id=ev.id,
                eventType=ev.event_type,
                actorId=ev.actor_id,
                targetId=ev.target_id,
                summary=summary,
                details=clean_details,
                createdAt=ev.created_at,
            )
        )

    return ListAuditEventsResponse(
        items=items,
        total=total,
        page=resolved_page,
        pageSize=resolved_page_size,
    )

