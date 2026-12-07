"""Case lifecycle and human-in-the-loop decisions.

    OPEN -> IN_REVIEW -> ESCALATED | DISMISSED | STR_FILED

The AI only fills `ai_recommendation`. Only a user with the `analyst` role can record a decision, a reason
is mandatory, and the human decision is stored separately from the AI recommendation. Every state change
writes an audit entry in the same DB transaction.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agent.investigator import Investigation, run_investigation
from app.cases import audit
from app.db.models import Case, CaseEvidence, Decision, User
from app.llm.base import LLMProvider

OPEN, IN_REVIEW, ESCALATED, DISMISSED, STR_FILED = "OPEN", "IN_REVIEW", "ESCALATED", "DISMISSED", "STR_FILED"
TERMINAL = {ESCALATED, DISMISSED, STR_FILED}
ACTION_TO_STATUS = {"ESCALATE": ESCALATED, "DISMISS": DISMISSED, "FILE_STR": STR_FILED}
MIN_REASON_LEN = 10


class CaseError(Exception):
    status_code = 400


class PermissionDenied(CaseError):
    status_code = 403


class InvalidTransition(CaseError):
    status_code = 409


async def save_investigation(session: AsyncSession, inv: Investigation, *, actor: str) -> Case:
    case = (await session.execute(select(Case).where(Case.alert_id == inv.alert.id))).scalar_one_or_none()
    if case is not None and case.status in TERMINAL:
        raise InvalidTransition(
            f"case {case.id} is already decided ({case.status}); it cannot be re-investigated"
        )
    if case is None:
        case = Case(alert_id=inv.alert.id, status=OPEN)
        session.add(case)
        await session.flush()
    else:
        await session.execute(delete(CaseEvidence).where(CaseEvidence.case_id == case.id))
    case.case_file = inv.case_file.model_dump()  # masked; unmasked only when served to an analyst
    case.pii_map = inv.masker.mapping
    case.ai_recommendation = inv.case_file.recommended_action
    case.flags = inv.flags
    case.llm_provider = inv.run_info["provider"]
    case.llm_model = inv.run_info["model"]
    case.prompt_version = inv.run_info["prompt_version"]
    session.add_all(
        CaseEvidence(case_id=case.id, ref_id=ref, evidence_type=etype, content=content)
        for ref, (etype, content) in inv.evidence.items.items()
    )
    inv.alert.status = "IN_CASE"
    audit.record(
        session,
        actor=actor,
        action="AGENT_RUN",
        entity_type="case",
        entity_id=case.id,
        details={
            **inv.run_info,
            "alert_id": inv.alert.id,
            "ai_recommendation": inv.case_file.recommended_action,
            "citation_verified_ratio": inv.flags["citation_verified_ratio"],
            "prompt_injection_flags": len(inv.flags["prompt_injection"]),
        },
    )
    return case


async def investigate_and_save(
    session: AsyncSession, alert_id: int, provider: LLMProvider, *, actor: str = "system:pipeline"
) -> Case:
    inv = await run_investigation(session, alert_id, provider)
    case = await save_investigation(session, inv, actor=actor)
    await session.commit()
    return case


async def get_case(session: AsyncSession, case_id: int) -> Case:
    case = (
        await session.execute(
            select(Case)
            .where(Case.id == case_id)
            .options(selectinload(Case.evidence), selectinload(Case.decisions), selectinload(Case.alert))
        )
    ).scalar_one_or_none()
    if case is None:
        raise LookupError(f"case {case_id} not found")
    return case


async def mark_viewed(session: AsyncSession, case: Case, user: User) -> None:
    """Viewing a case is audited; the first analyst view moves it OPEN -> IN_REVIEW."""
    if case.status == OPEN and user.role == "analyst":
        case.status = IN_REVIEW
        audit.record(
            session,
            actor=user.email,
            action="CASE_STATUS_CHANGED",
            entity_type="case",
            entity_id=case.id,
            details={"from": OPEN, "to": IN_REVIEW},
        )
    audit.record(
        session,
        actor=user.email,
        action="CASE_VIEWED",
        entity_type="case",
        entity_id=case.id,
        details={"role": user.role},
    )


async def decide(session: AsyncSession, case: Case, user: User, action: str, reason: str) -> Decision:
    if user.role != "analyst":
        audit.record(
            session,
            actor=user.email,
            action="DECISION_DENIED",
            entity_type="case",
            entity_id=case.id,
            details={"role": user.role, "attempted_action": action},
        )
        await session.commit()
        raise PermissionDenied("only analysts can decide cases")
    if action not in ACTION_TO_STATUS:
        raise CaseError(f"action must be one of {sorted(ACTION_TO_STATUS)}")
    reason = (reason or "").strip()
    if len(reason) < MIN_REASON_LEN:
        raise CaseError(f"a reason of at least {MIN_REASON_LEN} characters is required")
    if case.status in TERMINAL:
        raise InvalidTransition(f"case already decided ({case.status})")

    previous = case.status
    decision = Decision(
        case_id=case.id,
        user_id=user.id,
        action=action,
        reason=reason,
        ai_recommendation=case.ai_recommendation,
        agreed_with_ai=None if case.ai_recommendation is None else action == case.ai_recommendation,
    )
    session.add(decision)
    case.status = ACTION_TO_STATUS[action]
    case.alert.status = "CLOSED"
    await session.flush()
    details: dict[str, Any] = {
        "action": action,
        "reason": reason,
        "from": previous,
        "to": case.status,
        "ai_recommendation": case.ai_recommendation,
        "agreed_with_ai": decision.agreed_with_ai,
    }
    audit.record(
        session,
        actor=user.email,
        action="DECISION_RECORDED",
        entity_type="case",
        entity_id=case.id,
        details=details,
    )
    await session.commit()
    return decision
