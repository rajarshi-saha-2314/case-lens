from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import service
from app.core.deps import current_user, db_session
from app.db.models import Account, Case, User
from app.guardrails.pii import unmask

router = APIRouter(prefix="/cases", tags=["cases"])


class DecisionIn(BaseModel):
    action: str = Field(description="ESCALATE | DISMISS | FILE_STR")
    reason: str = Field(max_length=2000)


def decision_out(d) -> dict:
    return {
        "id": d.id,
        "action": d.action,
        "reason": d.reason,
        "ai_recommendation": d.ai_recommendation,
        "agreed_with_ai": d.agreed_with_ai,
        "user_id": d.user_id,
        "created_at": d.created_at.isoformat(),
    }


@router.get("")
async def list_cases(
    session: AsyncSession = Depends(db_session), _: User = Depends(current_user)
) -> list[dict]:
    cases = (await session.execute(select(Case).order_by(Case.id))).scalars().all()
    return [
        {
            "id": c.id,
            "alert_id": c.alert_id,
            "status": c.status,
            "ai_recommendation": c.ai_recommendation,
            "updated_at": c.updated_at.isoformat(),
        }
        for c in cases
    ]


@router.get("/{case_id}")
async def get_case(
    case_id: int, session: AsyncSession = Depends(db_session), user: User = Depends(current_user)
) -> dict:
    try:
        case = await service.get_case(session, case_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "case not found") from exc
    await service.mark_viewed(session, case, user)
    await session.commit()
    account = await session.get(Account, case.alert.account_id)
    await session.refresh(account, ["customer"])
    decisions = sorted(case.decisions, key=lambda d: d.id)
    return {
        "id": case.id,
        "status": case.status,
        "alert_id": case.alert_id,
        "alert": {
            "risk_score": case.alert.risk_score,
            "priority": case.alert.priority,
            "rule_score": case.alert.rule_score,
            "anomaly_score": case.alert.anomaly_score,
        },
        "account": {
            "id": account.id,
            "account_number": account.account_number,
            "customer_name": account.customer.full_name,
            "customer_type": account.customer.customer_type,
            "occupation": account.customer.occupation,
            "kyc_risk": account.customer.kyc_risk,
        },
        # The model only ever saw tokens; the analyst sees real values. The mapping itself is never returned.
        "case_file": unmask(case.case_file, case.pii_map) if case.case_file else None,
        "ai_recommendation": case.ai_recommendation,
        "ai": {
            "provider": case.llm_provider,
            "model": case.llm_model,
            "prompt_version": case.prompt_version,
            "disclaimer": "AI-generated draft. Requires analyst review. The AI recommends; the analyst decides.",
        },
        "flags": unmask(case.flags, case.pii_map),
        "evidence": {e.ref_id: {"type": e.evidence_type, "content": e.content} for e in case.evidence},
        "decisions": [decision_out(d) for d in decisions],
        "can_decide": user.role == "analyst" and case.status not in service.TERMINAL,
    }


@router.post("/{case_id}/decision", status_code=status.HTTP_201_CREATED)
async def decide(
    case_id: int,
    body: DecisionIn,
    session: AsyncSession = Depends(db_session),
    user: User = Depends(current_user),
) -> dict:
    """Role is enforced in the service layer (defence in depth) so a denied attempt is also audited."""
    try:
        case = await service.get_case(session, case_id)
        decision = await service.decide(session, case, user, body.action.upper(), body.reason)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "case not found") from exc
    except service.CaseError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {"case_status": case.status, "decision": decision_out(decision)}
