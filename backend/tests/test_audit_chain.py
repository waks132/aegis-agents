from __future__ import annotations

import pytest
from sqlalchemy import select, update

from app.core.db import SessionLocal
from app.models.audit import AuditEvent
from app.services.audit_service import AuditService


@pytest.mark.asyncio
async def test_audit_chain_is_valid_then_detects_tampering():
    async with SessionLocal() as db:
        audit = AuditService(db)
        for i in range(3):
            await audit.record(action=f"test.event_{i}", metadata={"i": i})
        await db.commit()
        assert await AuditService.verify_chain(db) is True

    # Tamper with a record's metadata directly -> chain must fail verification.
    async with SessionLocal() as db:
        first = (await db.scalars(select(AuditEvent).limit(1))).first()
        await db.execute(
            update(AuditEvent).where(AuditEvent.id == first.id).values(action="test.tampered")
        )
        await db.commit()
        assert await AuditService.verify_chain(db) is False
