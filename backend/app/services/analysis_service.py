import uuid
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.models.analysis import (
    Alternative,
    Analysis,
    AnalysisStatus,
    Criterion,
    EvidenceItem,
)
from app.models.audit import AuditEvent
from app.models.user import User, UserRole
from app.schemas.analysis import CreateAnalysisRequest


async def create_analysis(
    req: CreateAnalysisRequest,
    author: User,
    db: AsyncSession
) -> Analysis:
    """Creates a new Analysis entity with nested alternatives, criteria, and evidence."""
    analysis_id = f"anl-{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)

    analysis = Analysis(
        id=analysis_id,
        title=req.title,
        description=req.description,
        objective=req.objective,
        category=req.category,
        context=req.context,
        constraints=req.constraints,
        time_horizon=req.timeHorizon,
        status=AnalysisStatus.DRAFT.value,
        input_language=req.input_language,
        document_language=req.document_language,
        analysis_language=req.analysis_language,
        report_language=req.report_language,
        author_id=author.id,
        author=author.display_name,
        version=1,
        risk_score=0.0,
        requires_human_review=True,
        created_at=now,
        updated_at=now,
    )

    db.add(analysis)

    # Add alternatives
    for alt_in in req.alternatives:
        alt = Alternative(
            id=f"alt-{uuid.uuid4().hex[:8]}",
            analysis_id=analysis_id,
            name=alt_in.name,
            description=alt_in.description,
            origin=alt_in.origin,
            created_at=now,
        )
        db.add(alt)

    # Add criteria
    for crit_in in req.criteria:
        crit = Criterion(
            id=f"crt-{uuid.uuid4().hex[:8]}",
            analysis_id=analysis_id,
            name=crit_in.name,
            description=crit_in.description,
            type=crit_in.type,
            weight=crit_in.weight,
            unit=crit_in.unit,
            min_threshold=crit_in.minThreshold,
            created_at=now,
        )
        db.add(crit)

    # Add evidence items
    for ev_in in req.evidence:
        ev_id = ev_in.id or f"evi-{uuid.uuid4().hex[:8]}"
        ev = EvidenceItem(
            id=ev_id,
            analysis_id=analysis_id,
            title=ev_in.title,
            source=ev_in.source,
            source_type=ev_in.sourceType,
            kind=ev_in.kind,
            verification_status=ev_in.verificationStatus,
            source_language=ev_in.source_language,
            translation_status=ev_in.translation_status,
            original_text=ev_in.originalText,
            notes=ev_in.notes,
            url=ev_in.url,
            date=ev_in.date,
            created_at=now,
        )
        db.add(ev)

    # Record audit event
    audit = AuditEvent(
        event_type="ANALYSIS_CREATED",
        actor_id=author.id,
        target_id=analysis_id,
        details={
            "title": req.title,
            "category": req.category,
            "alternativesCount": len(req.alternatives),
            "criteriaCount": len(req.criteria),
            "evidenceCount": len(req.evidence),
        },
        created_at=now,
    )
    db.add(audit)

    await db.commit()
    return await get_analysis_by_id(analysis_id, db)


async def get_analysis_by_id(
    analysis_id: str,
    db: AsyncSession,
    current_user: Optional[User] = None,
) -> Analysis:
    """
    Fetches a single analysis by ID with all related entities loaded.
    When current_user is provided, enforces the shared server-side analysis
    object-level read authorization policy (SEC-01).
    """
    stmt = (
        select(Analysis)
        .options(
            selectinload(Analysis.alternatives),
            selectinload(Analysis.criteria),
            selectinload(Analysis.evidence_items),
            selectinload(Analysis.reviews),
        )
        .where(Analysis.id == analysis_id)
    )
    result = await db.execute(stmt)
    analysis = result.scalars().first()
    if not analysis:
        raise NotFoundError("Analysis", analysis_id)
    if current_user is not None:
        from app.services.review_service import verify_analysis_read_access

        verify_analysis_read_access(analysis, current_user)
    return analysis


async def list_analyses(
    db: AsyncSession,
    status: Optional[str] = None,
    category: Optional[str] = None,
    page: Optional[int] = None,
    page_size: Optional[int] = None,
    skip: Optional[int] = None,
    limit: Optional[int] = None,
    current_user: Optional[User] = None,
) -> Tuple[List[Analysis], int]:
    """
    Lists analyses with dual pagination support (page/page_size or skip/limit)
    and optional filtering. Enforces the reconciled, least-privilege RBAC visibility
    policy when current_user is provided (SEC-01):
    - administrator: sees all analyses.
    - reviewer: sees submitted/orchestrated/reviewable analyses (status != 'draft' or version > 1)
      plus any analyses authored by the reviewer; does not see other analysts' private unsubmitted drafts.
    - analyst: sees own analyses only (Analysis.author_id == current_user.id).
    - unsupported roles: rejected with HTTP 403 ForbiddenError (FORBIDDEN_ROLE).
    """
    base_query = select(Analysis)
    count_query = select(func.count(Analysis.id))

    if current_user is not None:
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
        if current_user.role == UserRole.ADMINISTRATOR.value:
            pass
        elif current_user.role == UserRole.REVIEWER.value:
            visibility_clause = or_(
                Analysis.author_id == current_user.id,
                Analysis.status != AnalysisStatus.DRAFT.value,
                Analysis.version > 1,
            )
            base_query = base_query.where(visibility_clause)
            count_query = count_query.where(visibility_clause)
        elif current_user.role == UserRole.ANALYST.value:
            visibility_clause = Analysis.author_id == current_user.id
            base_query = base_query.where(visibility_clause)
            count_query = count_query.where(visibility_clause)

    if status:
        base_query = base_query.where(Analysis.status == status)
        count_query = count_query.where(Analysis.status == status)
    if category:
        base_query = base_query.where(Analysis.category == category)
        count_query = count_query.where(Analysis.category == category)

    total_result = await db.execute(count_query)
    total = total_result.scalar_one()

    # Determine pagination bounds: skip/limit takes precedence if provided, otherwise page/page_size
    if skip is not None or limit is not None:
        offset_val = skip if skip is not None else 0
        limit_val = limit if limit is not None else 20
    else:
        p = page if page is not None and page >= 1 else 1
        ps = page_size if page_size is not None and page_size >= 1 else 50
        offset_val = (p - 1) * ps
        limit_val = ps

    stmt = (
        base_query
        .options(
            selectinload(Analysis.alternatives),
            selectinload(Analysis.criteria),
            selectinload(Analysis.evidence_items),
            selectinload(Analysis.reviews),
        )
        .order_by(Analysis.created_at.desc())
        .offset(offset_val)
        .limit(limit_val)
    )
    result = await db.execute(stmt)
    items = list(result.scalars().all())
    return items, total


async def submit_analysis(
    analysis_id: str,
    current_user: User,
    db: AsyncSession
) -> Analysis:
    """
    Submits an analysis for human review with row-level pessimistic locking.
    Enforces submission preconditions:
    - Status must be 'draft'
    - Caller must be the author or an administrator
    - Minimum entities required: objective, >= 2 alternatives, >= 1 criterion
    """
    # Acquire pessimistic row-level lock
    stmt = (
        select(Analysis)
        .options(
            selectinload(Analysis.alternatives),
            selectinload(Analysis.criteria),
            selectinload(Analysis.evidence_items),
            selectinload(Analysis.reviews),
        )
        .where(Analysis.id == analysis_id)
        .with_for_update()
    )
    result = await db.execute(stmt)
    analysis = result.scalars().first()
    if not analysis:
        raise NotFoundError("Analysis", analysis_id)

    # Ownership check
    if analysis.author_id != current_user.id and current_user.role != UserRole.ADMINISTRATOR.value:
        raise ForbiddenError(
            "Only the analysis author or an administrator can submit an analysis for review.",
            details={"authorId": analysis.author_id, "userId": current_user.id}
        )

    # State transition check
    if analysis.status != AnalysisStatus.DRAFT.value:
        raise ConflictError(
            f"Cannot submit analysis '{analysis_id}': Current status is '{analysis.status}', but must be 'draft'.",
            details={"currentStatus": analysis.status}
        )

    # Submission validation rules
    if not analysis.objective or not analysis.objective.strip():
        raise ValidationError("Analysis objective must not be empty upon submission.")

    if len(analysis.alternatives) < 2:
        raise ValidationError(
            f"Submission requires at least 2 alternatives for evaluation (found {len(analysis.alternatives)})."
        )

    if len(analysis.criteria) < 1:
        raise ValidationError("Submission requires at least 1 evaluation criterion.")

    # Apply transition to AWAITING_REVIEW
    analysis.status = AnalysisStatus.AWAITING_REVIEW.value
    analysis.updated_at = datetime.now(timezone.utc)

    audit = AuditEvent(
        event_type="ANALYSIS_SUBMITTED",
        actor_id=current_user.id,
        target_id=analysis_id,
        details={
            "previousStatus": AnalysisStatus.DRAFT.value,
            "newStatus": AnalysisStatus.AWAITING_REVIEW.value,
            "alternativesCount": len(analysis.alternatives),
            "criteriaCount": len(analysis.criteria),
        },
        created_at=datetime.now(timezone.utc),
    )
    db.add(audit)

    await db.commit()
    return await get_analysis_by_id(analysis_id, db)
