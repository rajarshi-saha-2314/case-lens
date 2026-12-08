"""Human-in-the-loop: case lifecycle, role-gated decisions, audit trail."""

import pytest
from sqlalchemy import select

from app.cases import service
from app.db.models import Alert, AuditLog, Decision, User
from app.llm.fake_provider import FakeProvider

pytestmark = pytest.mark.integration


async def user(session, email) -> User:
    return (await session.execute(select(User).where(User.email == email))).scalar_one()


async def fresh_case(session, rank: int = 1):
    alerts = (
        (await session.execute(select(Alert).order_by(Alert.risk_score.desc(), Alert.id))).scalars().all()
    )
    case = await service.investigate_and_save(session, alerts[rank].id, FakeProvider())
    return await service.get_case(session, case.id)


async def last_audit(session, action, entity_id):
    return (
        (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.action == action, AuditLog.entity_id == str(entity_id))
                .order_by(AuditLog.id.desc())
            )
        )
        .scalars()
        .first()
    )


async def test_viewer_cannot_decide_and_attempt_is_audited(pipeline_db, session):
    case = await fresh_case(session, rank=2)
    viewer = await user(session, "viewer@demo")
    with pytest.raises(service.PermissionDenied):
        await service.decide(session, case, viewer, "DISMISS", "Looks fine to me, closing it.")
    assert await last_audit(session, "DECISION_DENIED", case.id) is not None
    assert (await session.execute(select(Decision).where(Decision.case_id == case.id))).first() is None
    await session.refresh(case)
    assert case.status == "OPEN"


async def test_analyst_view_moves_case_to_review_and_is_audited(pipeline_db, session):
    case = await fresh_case(session, rank=3)
    await service.mark_viewed(session, case, await user(session, "viewer@demo"))
    assert case.status == "OPEN"  # viewers can look but do not start the review
    await service.mark_viewed(session, case, await user(session, "analyst@demo"))
    await session.commit()
    assert case.status == "IN_REVIEW"
    assert await last_audit(session, "CASE_VIEWED", case.id) is not None
    assert (await last_audit(session, "CASE_STATUS_CHANGED", case.id)).details == {
        "from": "OPEN",
        "to": "IN_REVIEW",
    }


@pytest.mark.parametrize("reason", ["", "   ", "ok"])
async def test_decision_requires_a_reason(pipeline_db, session, reason):
    case = await fresh_case(session, rank=4)
    with pytest.raises(service.CaseError, match="reason"):
        await service.decide(session, case, await user(session, "analyst@demo"), "ESCALATE", reason)


async def test_human_decision_stored_separately_from_ai_recommendation(pipeline_db, session):
    case = await fresh_case(session, rank=5)
    analyst = await user(session, "analyst@demo")
    ai = case.ai_recommendation
    human = "DISMISS" if ai != "DISMISS" else "ESCALATE"  # the human overrides the AI
    decision = await service.decide(
        session, case, analyst, human, "Verified with branch: documented business income."
    )
    assert decision.action == human and decision.ai_recommendation == ai and decision.agreed_with_ai is False
    assert (
        case.status == service.ACTION_TO_STATUS[human] and case.ai_recommendation == ai
    )  # AI output untouched
    assert case.alert.status == "CLOSED"
    entry = await last_audit(session, "DECISION_RECORDED", case.id)
    assert entry.actor == "analyst@demo" and entry.details["agreed_with_ai"] is False

    with pytest.raises(service.InvalidTransition):  # decided cases are final
        await service.decide(session, case, analyst, "FILE_STR", "Changed my mind about this one.")
    with pytest.raises(service.InvalidTransition):  # and cannot be re-investigated
        await service.investigate_and_save(session, case.alert_id, FakeProvider())
    await session.rollback()


async def test_invalid_action_rejected(pipeline_db, session):
    case = await fresh_case(session, rank=6)
    with pytest.raises(service.CaseError):
        await service.decide(
            session, case, await user(session, "analyst@demo"), "FREEZE", "Freeze it right now please."
        )
