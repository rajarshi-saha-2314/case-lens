"""DB-backed rate limit for expensive LLM re-runs: counts this user's audited requests in the last hour.

Using the audit log (instead of process memory) means the limit survives restarts and holds across
multiple instances, and every request is audited anyway.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog

RERUN_ACTION = "INVESTIGATION_REQUESTED"


async def reruns_in_last_hour(session: AsyncSession, actor: str) -> int:
    since = datetime.now(UTC) - timedelta(hours=1)
    return (
        await session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == RERUN_ACTION, AuditLog.actor == actor, AuditLog.ts >= since)
        )
        or 0
    )
