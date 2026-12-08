from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import current_user, db_session
from app.db.models import AuditLog, User

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
async def list_audit(
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    actor: str | None = None,
    limit: int = Query(100, le=500),
    offset: int = 0,
    session: AsyncSession = Depends(db_session),
    _: User = Depends(current_user),
) -> dict:
    """Read-only. The audit log has no update/delete endpoints, and the DB rejects UPDATE/DELETE."""
    q = select(AuditLog)
    for col, val in (
        (AuditLog.action, action),
        (AuditLog.entity_type, entity_type),
        (AuditLog.entity_id, entity_id),
        (AuditLog.actor, actor),
    ):
        if val:
            q = q.where(col == val)
    total = await session.scalar(select(func.count()).select_from(q.subquery()))
    rows = (await session.execute(q.order_by(AuditLog.id.desc()).limit(limit).offset(offset))).scalars().all()
    return {
        "total": total,
        "items": [
            {
                "id": r.id,
                "ts": r.ts.isoformat(),
                "actor": r.actor,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "metadata": r.details,
            }
            for r in rows
        ],
    }
