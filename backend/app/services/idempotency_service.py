import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Tuple
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import IdempotencyPayloadMismatchError
from app.models.idempotency import IdempotencyKey


def compute_request_fingerprint(payload: Dict[str, Any]) -> str:
    """Computes a deterministic SHA-256 hash of canonical sorted JSON."""
    canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


async def execute_with_idempotency(
    idempotency_key: str,
    endpoint: str,
    payload: Dict[str, Any],
    operation_coroutine: Callable[[AsyncSession], Any],
    db: AsyncSession,
) -> Tuple[Any, bool]:
    """
    Executes a database-mutating operation protected by transactional idempotency.
    Returns: (response_data, was_cached: bool)

    Scope of Protection:
    Guarantees exactly-once execution strictly for mutations committed within
    the same PostgreSQL transaction. External non-transactional effects (emails/webhooks)
    must be managed via an outbox pattern.
    """
    fingerprint = compute_request_fingerprint(payload)
    now = datetime.now(timezone.utc)

    # 1. Insert record if not exists
    insert_stmt = (
        insert(IdempotencyKey)
        .values(
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            endpoint=endpoint,
            status="IN_PROGRESS",
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    await db.execute(insert_stmt)

    # 2. Acquire row lock on the idempotency record
    stmt = (
        select(IdempotencyKey)
        .where(IdempotencyKey.idempotency_key == idempotency_key)
        .with_for_update()
    )
    res = await db.execute(stmt)
    record = res.scalars().first()

    # 3. Check if already resolved
    if record and record.status == "RESOLVED":
        if record.request_fingerprint != fingerprint:
            raise IdempotencyPayloadMismatchError(key=idempotency_key)
        # Return cached outcome without re-executing operation
        return record.response_body, True

    # 4. Handle failed retry or fresh execution
    if record and record.status == "FAILED":
        record.status = "IN_PROGRESS"
        record.request_fingerprint = fingerprint
        record.updated_at = now

    # 5. Execute operation inside transaction
    try:
        op_result = await operation_coroutine(db)

        # Update record to RESOLVED
        record.status = "RESOLVED"
        record.response_code = 200
        # Serialized representation for cache
        record.response_body = op_result if isinstance(op_result, dict) else {"result": "success"}
        record.updated_at = datetime.now(timezone.utc)

        await db.commit()
        return op_result, False

    except Exception:
        await db.rollback()
        # Mark FAILED in separate operation so caller can retry safely
        record.status = "FAILED"
        record.updated_at = datetime.now(timezone.utc)
        await db.commit()
        raise
