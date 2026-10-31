import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.anyio
async def test_audit_events_immutability_trigger_rejects_update_and_delete(db_session: AsyncSession):
    """
    CRITICAL AUDIT VERIFICATION:
    Proves that the PostgreSQL database trigger 'trg_audit_events_immutable'
    actively rejects any UPDATE or DELETE operation on 'audit_events' at the storage engine level.
    """
    # 1. Insert a baseline audit event
    insert_sql = text("""
        INSERT INTO audit_events (event_type, actor_id, target_id, details)
        VALUES ('SECURITY_BASE_EVENT', 'auditor_01', 'target_rec_101', '{"status": "original"}')
        RETURNING id;
    """)
    result = await db_session.execute(insert_sql)
    event_id = result.scalar_one()
    await db_session.commit()

    # 2. Attempt an UPDATE operation (MUST BE REJECTED BY DATABASE TRIGGER)
    update_sql = text("""
        UPDATE audit_events
        SET event_type = 'TAMPERED_AUDIT_LOG'
        WHERE id = :id;
    """)

    with pytest.raises(DBAPIError) as exc_update:
        await db_session.execute(update_sql, {"id": event_id})
        await db_session.commit()

    # Verify PostgreSQL trigger message
    assert "Audit records are immutable and append-only" in str(exc_update.value)
    assert "UPDATE and DELETE operations are strictly prohibited" in str(exc_update.value)

    # Roll back the failed transaction
    await db_session.rollback()

    # 3. Attempt a DELETE operation (MUST BE REJECTED BY DATABASE TRIGGER)
    delete_sql = text("""
        DELETE FROM audit_events
        WHERE id = :id;
    """)

    with pytest.raises(DBAPIError) as exc_delete:
        await db_session.execute(delete_sql, {"id": event_id})
        await db_session.commit()

    # Verify PostgreSQL trigger message
    assert "Audit records are immutable and append-only" in str(exc_delete.value)
    assert "UPDATE and DELETE operations are strictly prohibited" in str(exc_delete.value)

    # Roll back the failed transaction
    await db_session.rollback()

    # 4. Verify that the original audit record is still intact and untampered
    verify_sql = text("""
        SELECT event_type, actor_id, target_id
        FROM audit_events
        WHERE id = :id;
    """)
    res = await db_session.execute(verify_sql, {"id": event_id})
    row = res.fetchone()
    assert row is not None
    assert row[0] == "SECURITY_BASE_EVENT"
    assert row[1] == "auditor_01"
    assert row[2] == "target_rec_101"
