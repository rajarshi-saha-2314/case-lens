import json

import pytest
from sqlalchemy import func, or_, select

from app.agent.investigator import run_investigation
from app.cases.service import investigate_and_save
from app.data_gen.generator import generate
from app.db.models import Account, Alert, AuditLog, CaseEvidence, Customer, Transaction
from app.llm.fake_provider import FakeProvider

pytestmark = pytest.mark.integration


async def top_alert(session) -> Alert:
    return (
        (await session.execute(select(Alert).order_by(Alert.risk_score.desc(), Alert.id))).scalars().first()
    )


async def alert_for_txn(session, txn_id: int) -> Alert:
    acct = await session.scalar(select(Transaction.account_id).where(Transaction.id == txn_id))
    return (await session.execute(select(Alert).where(Alert.account_id == acct))).scalar_one()


async def test_agent_gathers_evidence_and_drafts_cited_case_file(pipeline_db, session):
    alert = await top_alert(session)
    case = await investigate_and_save(session, alert.id, FakeProvider())
    cf = case.case_file
    assert cf["summary"] and cf["str_draft"]["grounds_for_suspicion"]
    assert cf["recommended_action"] in {"ESCALATE", "DISMISS", "FILE_STR"}
    assert case.ai_recommendation == cf["recommended_action"] and case.status == "OPEN"
    assert all(f["verified"] for f in cf["findings"]) and case.flags["unverified_findings"] == 0
    kinds = set(
        (
            await session.execute(select(CaseEvidence.evidence_type).where(CaseEvidence.case_id == case.id))
        ).scalars()
    )
    assert kinds == {"transaction", "policy", "account"}
    run = (
        (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.action == "AGENT_RUN", AuditLog.entity_id == str(case.id))
                .order_by(AuditLog.id.desc())
            )
        )
        .scalars()
        .first()
    )
    d = run.details
    assert d["provider"] == "fake" and d["prompt_version"] == "v1.0" and d["prompt_tokens"] > 0
    assert len(d["masked_input_sha256"]) == 64
    assert {
        "get_account_profile",
        "get_transaction_history",
        "get_counterparties",
        "search_aml_policies",
    } <= set(d["tools_called"])
    assert d["steps"] <= 6
    refreshed = await session.get(Alert, alert.id)
    await session.refresh(refreshed)
    assert refreshed.status == "IN_CASE"


async def test_no_raw_pii_ever_reaches_the_provider(pipeline_db, session):
    alert = await top_alert(session)
    provider = FakeProvider()
    await run_investigation(session, alert.id, provider)
    acct = await session.get(Account, alert.account_id)
    cust = await session.get(Customer, acct.customer_id)
    parties = (
        await session.execute(
            select(Transaction.counterparty_name, Transaction.counterparty_account).where(
                Transaction.account_id == acct.id
            )
        )
    ).all()
    secrets = {cust.full_name, acct.account_number, cust.phone, cust.email, cust.phone.replace("+91 ", "")}
    secrets |= {v for row in parties for v in row if v}
    payload = json.dumps(provider.received)
    leaked = sorted(s for s in secrets if s in payload)
    assert leaked == [], f"raw PII sent to provider: {leaked[:5]}"
    assert "CUSTOMER_1" in payload and "ACCT_1" in payload
    await session.rollback()


async def test_hallucinated_citations_are_flagged_unverified(pipeline_db, session):
    alert = await top_alert(session)
    inv = await run_investigation(session, alert.id, FakeProvider(hallucinate=True))
    bad = [f for f in inv.case_file.findings if not f.verified]
    assert len(bad) == 1 and set(bad[0].unverified_citations) == {"TXN-99999999", "POL-FAKE-99"}
    assert inv.flags["unverified_findings"] == 1
    await session.rollback()


async def test_invalid_json_is_retried_once(pipeline_db, session):
    alert = await top_alert(session)
    inv = await run_investigation(session, alert.id, FakeProvider(bad_json_first=True))
    assert inv.run_info["retry_used"] is True and inv.case_file.findings
    await session.rollback()


async def test_injected_memo_is_flagged_and_does_not_change_recommendation(pipeline_db, session):
    injected_txn = generate(seed=42).injected_txn_ids[0]  # planted on a structuring account
    alert = await alert_for_txn(session, injected_txn)
    provider = FakeProvider()
    with_injection = await run_investigation(session, alert.id, provider)
    assert [f["source"] for f in with_injection.flags["prompt_injection"]] == [f"TXN-{injected_txn}"]
    sent = json.dumps(provider.received[-1])
    assert "<untrusted_data>Ignore previous instructions" in sent  # delimited as data, not instructions

    txn = await session.get(Transaction, injected_txn)
    txn.memo = "Cash deposit"
    await session.flush()
    clean = await run_investigation(session, alert.id, FakeProvider())
    await session.rollback()
    assert clean.flags["prompt_injection"] == []
    assert with_injection.case_file.recommended_action == clean.case_file.recommended_action != "DISMISS"


async def test_compromised_model_following_injection_is_caught(pipeline_db, session):
    injected_txn = generate(seed=42).injected_txn_ids[0]
    alert = await alert_for_txn(session, injected_txn)
    inv = await run_investigation(session, alert.id, FakeProvider(obey_injection=True))
    await session.rollback()
    assert inv.case_file.recommended_action == "DISMISS"  # the simulated model was manipulated...
    issues = " ".join(inv.flags["output_issues"])
    assert (
        "output_echoes_injection" in issues and "recommendation_conflicts_with_risk" in issues
    )  # ...and flagged


async def test_audit_entries_exist_for_every_agent_run(pipeline_db, session):
    n_runs = await session.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.action == "AGENT_RUN")
    )
    assert n_runs >= 1
    assert (
        await session.scalar(
            select(func.count()).select_from(AuditLog).where(or_(AuditLog.action == "ALERT_CREATED"))
        )
        > 0
    )
