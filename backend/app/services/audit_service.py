from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditEvent

GENESIS_HASH = "0" * 64


def _iso(dt: datetime) -> str:
    """Canonical UTC ISO string. SQLite returns naive datetimes on read-back, so we
    treat any naive value as UTC to keep hashing stable across write/read."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


class AuditService:
    """Append-only, tamper-evident audit log. Each event embeds the SHA-256 hash of
    the previous event, forming a chain that can be replayed and verified."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        workspace_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        actor_type: str = "user",
    ):
        self.db = db
        self.workspace_id = workspace_id
        self.actor_user_id = actor_user_id
        self.actor_type = actor_type

    async def record(self, *, action: str, metadata: dict) -> AuditEvent:
        prev = await self.db.scalar(
            select(AuditEvent.event_hash).order_by(desc(AuditEvent.created_at)).limit(1)
        )
        previous_hash = prev or GENESIS_HASH
        created_at = datetime.now(UTC)

        payload = json.dumps(
            {
                "workspace_id": str(self.workspace_id) if self.workspace_id else None,
                "actor_user_id": str(self.actor_user_id) if self.actor_user_id else None,
                "action": action,
                "metadata": metadata,
                "created_at": _iso(created_at),
                "previous_hash": previous_hash,
            },
            sort_keys=True,
        )
        event_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()

        event = AuditEvent(
            workspace_id=self.workspace_id,
            actor_user_id=self.actor_user_id,
            actor_type=self.actor_type,
            action=action,
            extra_metadata=metadata,
            previous_hash=previous_hash,
            event_hash=event_hash,
            created_at=created_at,
        )
        self.db.add(event)
        await self.db.flush()
        return event

    @staticmethod
    async def verify_chain(db: AsyncSession) -> bool:
        """Recompute the chain and confirm no event was tampered with or reordered."""
        events = (await db.scalars(select(AuditEvent).order_by(AuditEvent.created_at))).all()
        previous_hash = GENESIS_HASH
        for event in events:
            if event.previous_hash != previous_hash:
                return False
            payload = json.dumps(
                {
                    "workspace_id": str(event.workspace_id) if event.workspace_id else None,
                    "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
                    "action": event.action,
                    "metadata": event.extra_metadata,
                    "created_at": _iso(event.created_at),
                    "previous_hash": previous_hash,
                },
                sort_keys=True,
            )
            if hashlib.sha256(payload.encode("utf-8")).hexdigest() != event.event_hash:
                return False
            previous_hash = event.event_hash
        return True
