"""Append-only audit log.

`record()` adds the entry to the caller's session, so it commits (or rolls back) in the SAME database
transaction as the action it describes. There is no update/delete API, and a Postgres trigger rejects
UPDATE / DELETE / TRUNCATE on the table (see migration 0001).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog


def record(
    session: AsyncSession,
    *,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str | int | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        details=details or {},
    )
    session.add(entry)
    return entry
