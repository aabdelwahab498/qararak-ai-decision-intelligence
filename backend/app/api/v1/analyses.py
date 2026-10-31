from typing import List, Optional
from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_role
from app.core.database import get_db
from app.models.analysis import Analysis, AnalysisStatus
from app.models.user import User, UserRole
from app.schemas.analysis import (
    AlternativeResponse,
    AnalysisResponse,
    CreateAnalysisRequest,
    CriterionResponse,
    EvidenceResponse,
    ListAnalysesResponse,
    SubmitResponse,
)
from app.schemas.review import (
    HumanReviewResponse,
    ListAuditEventsResponse,
    ListReviewsResponse,
    SubmitReviewRequest,
)
from app.orchestration.lifecycle import (
    AnalysisLifecycleOrchestrator,
    AnalysisLifecycleResultsResponse,
    LifecycleExecutionResult,
    get_lifecycle_orchestrator,
)
from app.services import analysis_service, idempotency_service, review_service

router = APIRouter(prefix="/api/v1/analyses", tags=["Analyses"])


def format_analysis_response(a: Analysis) -> AnalysisResponse:
    """Helper formatting Analysis ORM instance into camelCase AnalysisResponse."""
    evidence_items = [
        EvidenceResponse(
            id=e.id,
            title=e.title,
            source=e.source,
            source_type=e.source_type,
            kind=e.kind,
            verification_status=e.verification_status,
            source_language=e.source_language,
            translation_status=e.translation_status,
            original_text=e.original_text,
            notes=e.notes,
            url=e.url,
            date=e.date,
        )
        for e in (a.evidence_items or [])
    ]

    alternatives = [
        AlternativeResponse(
            id=alt.id,
            name=alt.name,
            description=alt.description,
            origin=alt.origin,
        )
        for alt in (a.alternatives or [])
    ]

    criteria = [
        CriterionResponse(
            id=c.id,
            name=c.name,
            description=c.description,
            type=c.type,
            weight=c.weight,
            unit=c.unit,
            min_threshold=c.min_threshold,
        )
        for c in (a.criteria or [])
    ]

    # Resolve latest review if reviews exist
    latest_review = None
    if a.reviews and len(a.reviews) > 0:
        r = a.reviews[0]  # Ordered by reviewed_at DESC
        latest_review = HumanReviewResponse(
            id=r.id,
            analysis_id=r.analysis_id,
            reviewer_id=r.reviewer_id,
            reviewer_name=r.reviewer_name,
            decision=r.decision,
            comment=r.comment,
            comments=r.comment,
            reviewed_at=r.reviewed_at,
        )

    return AnalysisResponse(
        id=a.id,
        title=a.title,
        description=a.description,
        objective=a.objective,
        category=a.category,
        context=a.context,
        constraints=a.constraints,
        time_horizon=a.time_horizon,
        status=a.status,
        input_language=a.input_language,
        document_language=a.document_language,
        analysis_language=a.analysis_language,
        report_language=a.report_language,
        author=a.author,
        author_id=a.author_id,
        version=a.version,
        risk_score=a.risk_score,
        requires_human_review=a.requires_human_review,
        created_at=a.created_at,
        updated_at=a.updated_at,
        evidence=evidence_items,
        alternatives=alternatives,
        criteria=criteria,
        review=latest_review,
    )


@router.post("", response_model=AnalysisResponse, status_code=status.HTTP_201_CREATED)
async def create_analysis(
    req: CreateAnalysisRequest,
    current_user: User = Depends(require_role(UserRole.ANALYST.value, UserRole.ADMINISTRATOR.value)),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    """
    Creates a new analysis.
    Accepts hybrid request casing (snake_case language fields + camelCase domain fields).
    Supports optional Idempotency-Key header.
    """
    if idempotency_key:
        async def op(session: AsyncSession):
            created = await analysis_service.create_analysis(req, current_user, session)
            return format_analysis_response(created).model_dump(mode="json")

        res, was_cached = await idempotency_service.execute_with_idempotency(
            idempotency_key=idempotency_key,
            endpoint="/api/v1/analyses",
            payload=req.model_dump(mode="json"),
            operation_coroutine=op,
            db=db,
        )
        return AnalysisResponse(**res)

    created = await analysis_service.create_analysis(req, current_user, db)
    return format_analysis_response(created)


@router.get("", response_model=ListAnalysesResponse)
async def list_analyses(
    status: Optional[str] = Query(None, description="Optional status filter"),
    category: Optional[str] = Query(None, description="Optional category filter"),
    page: Optional[int] = Query(None, ge=1, description="Page number (1-based)"),
    page_size: Optional[int] = Query(None, ge=1, le=100, description="Items per page"),
    skip: Optional[int] = Query(None, ge=0, description="Number of items to skip"),
    limit: Optional[int] = Query(None, ge=1, le=100, description="Maximum items to return"),
    current_user: User = Depends(
        require_role(
            UserRole.ANALYST.value,
            UserRole.REVIEWER.value,
            UserRole.ADMINISTRATOR.value,
        )
    ),
    db: AsyncSession = Depends(get_db),
):
    """
    Lists analyses matching the exact wrapper shape: {"items": [...], "total": count}.
    Supports dual pagination parameters (page/page_size and skip/limit).
    Enforces shared server-side RBAC and object-level visibility policy.
    """
    items, total = await analysis_service.list_analyses(
        db=db,
        status=status,
        category=category,
        page=page,
        page_size=page_size,
        skip=skip,
        limit=limit,
        current_user=current_user,
    )
    return ListAnalysesResponse(
        items=[format_analysis_response(a) for a in items],
        total=total,
    )


@router.get("/{id}", response_model=AnalysisResponse)
async def get_analysis(
    id: str,
    current_user: User = Depends(
        require_role(
            UserRole.ANALYST.value,
            UserRole.REVIEWER.value,
            UserRole.ADMINISTRATOR.value,
        )
    ),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieves an analysis by ID.
    Enforces shared server-side object-level read authorization (SEC-01).
    Preserves invariant: evidence is always returned as a non-null list.
    """
    analysis = await analysis_service.get_analysis_by_id(id, db, current_user=current_user)
    return format_analysis_response(analysis)


@router.post("/{id}/submit", response_model=SubmitResponse)
async def submit_analysis(
    id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Submits a draft analysis for human review.
    Enforces author ownership and entity completeness (>= 2 alternatives, >= 1 criterion).
    """
    submitted = await analysis_service.submit_analysis(id, current_user, db)
    return SubmitResponse(
        analysis_id=submitted.id,
        status=submitted.status,
        submitted_at=submitted.updated_at,
    )


@router.post("/{id}/orchestrate", response_model=LifecycleExecutionResult)
async def orchestrate_analysis_lifecycle(
    id: str,
    include_terrain: Optional[bool] = Query(None, description="Explicit flag to force include/exclude GDAL terrain analysis"),
    max_concurrency: int = Query(4, ge=1, le=8, description="Maximum concurrent tasks"),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(require_role(UserRole.ANALYST.value, UserRole.ADMINISTRATOR.value)),
    db: AsyncSession = Depends(get_db),
    orchestrator: AnalysisLifecycleOrchestrator = Depends(get_lifecycle_orchestrator),
):
    """
    Executes the full multi-agent decision intelligence lifecycle (ADR-009 Phase 3D):
    Analysis Submission -> Central Orchestrator -> Specialized Agents -> QA Validation -> Recommendation -> Human Review.
    """
    if idempotency_key:
        async def op(session: AsyncSession):
            result = await orchestrator.execute_analysis_lifecycle(
                analysis_id=id,
                current_user=current_user,
                db=session,
                include_terrain=include_terrain,
                max_concurrency=max_concurrency,
            )
            return result.model_dump(mode="json")

        res_payload, _ = await idempotency_service.execute_with_idempotency(
            idempotency_key=idempotency_key,
            endpoint=f"/api/v1/analyses/{id}/orchestrate",
            payload={"id": id, "include_terrain": include_terrain, "max_concurrency": max_concurrency},
            operation_coroutine=op,
            db=db,
        )
        return LifecycleExecutionResult(**res_payload)

    return await orchestrator.execute_analysis_lifecycle(
        analysis_id=id,
        current_user=current_user,
        db=db,
        include_terrain=include_terrain,
        max_concurrency=max_concurrency,
    )


@router.get("/{id}/results", response_model=AnalysisLifecycleResultsResponse)
async def get_analysis_lifecycle_results(
    id: str,
    current_user: User = Depends(
        require_role(
            UserRole.ANALYST.value,
            UserRole.REVIEWER.value,
            UserRole.ADMINISTRATOR.value,
        )
    ),
    db: AsyncSession = Depends(get_db),
    orchestrator: AnalysisLifecycleOrchestrator = Depends(get_lifecycle_orchestrator),
):
    """
    Retrieves the latest authoritative multi-agent lifecycle execution results
    (including all six agent outputs, stage execution statuses, QA findings,
    and recommendation briefing) for an analysis.
    Enforces role restrictions and object-level ownership authorization.
    """
    return await orchestrator.get_latest_lifecycle_result(
        analysis_id=id,
        current_user=current_user,
        db=db,
    )


@router.post("/{id}/review", response_model=HumanReviewResponse)
async def submit_review(
    id: str,
    req: SubmitReviewRequest,
    current_user: User = Depends(require_role(UserRole.REVIEWER.value, UserRole.ADMINISTRATOR.value)),
    db: AsyncSession = Depends(get_db),
):
    """
    Submits a human review decision with:
    1. Separation of duties: Analysis author cannot review own work (HTTP 403).
    2. Concurrency control: Row-level pessimistic locking (SELECT ... FOR UPDATE).
    3. Conflict detection: Returns HTTP 409 if analysis is already finalized.
    """
    review = await review_service.submit_review_transactional(id, req, current_user, db)
    return HumanReviewResponse(
        id=review.id,
        analysis_id=review.analysis_id,
        reviewer_id=review.reviewer_id,
        reviewer_name=review.reviewer_name,
        decision=review.decision,
        comment=review.comment,
        comments=review.comment,
        reviewed_at=review.reviewed_at,
    )


@router.get("/{id}/reviews", response_model=ListReviewsResponse)
async def get_analysis_reviews(
    id: str,
    current_user: User = Depends(
        require_role(
            UserRole.ANALYST.value,
            UserRole.REVIEWER.value,
            UserRole.ADMINISTRATOR.value,
        )
    ),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns the complete append-only review audit history for an analysis.
    Enforces role and object-level visibility restrictions.
    """
    reviews = await review_service.list_reviews_for_analysis(id, db, current_user=current_user)
    items = [
        HumanReviewResponse(
            id=r.id,
            analysis_id=r.analysis_id,
            reviewer_id=r.reviewer_id,
            reviewer_name=r.reviewer_name,
            decision=r.decision,
            comment=r.comment,
            comments=r.comment,
            reviewed_at=r.reviewed_at,
        )
        for r in reviews
    ]
    return ListReviewsResponse(items=items, total=len(items))


@router.get("/{id}/audit", response_model=ListAuditEventsResponse)
async def get_analysis_audit_events(
    id: str,
    page: int = Query(1, ge=1, description="Page number (1-based)"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page (bounded max 100)"),
    skip: Optional[int] = Query(None, ge=0, description="Number of items to skip"),
    limit: Optional[int] = Query(None, ge=1, le=100, description="Maximum items to return (bounded max 100)"),
    current_user: User = Depends(
        require_role(
            UserRole.ANALYST.value,
            UserRole.REVIEWER.value,
            UserRole.ADMINISTRATOR.value,
        )
    ),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns paginated, sanitized governance audit events for an analysis.
    Strictly omits full 'lifecycleResult' blobs and credentials/secrets.
    Enforces role restrictions and object-level ownership/visibility rules.
    """
    return await review_service.list_audit_events_for_analysis(
        analysis_id=id,
        current_user=current_user,
        db=db,
        page=page,
        page_size=page_size,
        skip=skip,
        limit=limit,
    )

