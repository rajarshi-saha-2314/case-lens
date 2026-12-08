from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.cases import audit
from app.cases.service import CaseError, investigate_and_save
from app.core.config import get_settings
from app.core.deps import current_user, db_session, require_role
from app.core.rate_limit import RERUN_ACTION, reruns_in_last_hour
from app.db.models import Account, Alert, User
from app.llm.factory import ProviderConfigError, get_provider

router = APIRouter(prefix="/alerts", tags=["alerts"])


def alert_out(a: Alert, account: Account) -> dict:
    return {
        "id": a.id,
        "account_id": a.account_id,
        "account_number": account.account_number,
        "customer_name": account.customer.full_name,
        "customer_type": account.customer.customer_type,
        "risk_score": a.risk_score,
        "priority": a.priority,
        "rule_score": a.rule_score,
        "anomaly_score": a.anomaly_score,
        "status": a.status,
        "created_at": a.created_at.isoformat(),
        "rules": sorted({h.rule_id for h in a.rule_hits}),
        "case": None
        if a.case is None
        else {"id": a.case.id, "status": a.case.status, "ai_recommendation": a.case.ai_recommendation},
    }


def _query():
    return (
        select(Alert, Account)
        .join(Account, Account.id == Alert.account_id)
        .options(selectinload(Alert.rule_hits), selectinload(Alert.case), selectinload(Account.customer))
    )


@router.get("")
async def list_alerts(
    priority: str | None = None,
    rule: str | None = None,
    status_: str | None = Query(None, alias="status"),
    limit: int = Query(100, le=500),
    offset: int = 0,
    session: AsyncSession = Depends(db_session),
    _: User = Depends(current_user),
) -> dict:
    rows = (await session.execute(_query().order_by(Alert.risk_score.desc(), Alert.id))).all()
    items = [alert_out(a, acc) for a, acc in rows]
    if priority:
        items = [i for i in items if i["priority"] == priority.upper()]
    if rule:
        items = [i for i in items if rule.upper() in i["rules"]]
    if status_:
        items = [i for i in items if i["status"] == status_.upper()]
    return {"total": len(items), "items": items[offset : offset + limit]}


@router.get("/{alert_id}")
async def get_alert(
    alert_id: int, session: AsyncSession = Depends(db_session), _: User = Depends(current_user)
) -> dict:
    row = (await session.execute(_query().where(Alert.id == alert_id))).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "alert not found")
    a, acc = row
    return {
        **alert_out(a, acc),
        "features": a.features,
        "rule_hits": [
            {
                "rule_id": h.rule_id,
                "severity": h.severity,
                "description": h.description,
                "txn_ids": h.txn_ids,
                "details": h.details,
            }
            for h in a.rule_hits
        ],
    }


@router.post("/{alert_id}/investigate")
async def investigate(
    alert_id: int, session: AsyncSession = Depends(db_session), user: User = Depends(require_role("analyst"))
) -> dict:
    """Re-run (or first run) the AI investigation. Rate-limited per user; can be disabled by env flag."""
    s = get_settings()
    if not s.rerun_enabled:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Live investigations are disabled on this deployment"
        )
    if await session.get(Alert, alert_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "alert not found")
    used = await reruns_in_last_hour(session, user.email)
    if used >= s.rerun_rate_limit_per_hour:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Rate limit: {s.rerun_rate_limit_per_hour} investigations per hour",
            headers={"Retry-After": "3600"},
        )
    try:
        provider = get_provider()
    except ProviderConfigError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    audit.record(
        session,
        actor=user.email,
        action=RERUN_ACTION,
        entity_type="alert",
        entity_id=alert_id,
        details={"provider": provider.name},
    )
    await session.commit()  # count the attempt even if the LLM call fails
    try:
        case = await investigate_and_save(session, alert_id, provider, actor=user.email)
    except CaseError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {"case_id": case.id, "remaining_this_hour": s.rerun_rate_limit_per_hour - used - 1}
