"""DB side of detection: load the population into frames, persist ranked alerts + rule hits + audit."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import audit
from app.db.models import Account, Alert, Customer, RuleHit, Transaction
from app.detection.service import AccountRisk


async def load_frames(session: AsyncSession) -> dict[str, pd.DataFrame]:
    """Detection inputs only: ground-truth label columns are deliberately NOT selected."""
    cust = (await session.execute(select(Customer.id, Customer.full_name))).all()
    acct = (await session.execute(select(Account.id, Account.customer_id))).all()
    txn = (
        await session.execute(
            select(
                Transaction.id,
                Transaction.account_id,
                Transaction.ts,
                Transaction.amount,
                Transaction.direction,
                Transaction.channel,
                Transaction.counterparty_name,
                Transaction.counterparty_account,
                Transaction.memo,
            )
        )
    ).all()
    transactions = pd.DataFrame(
        txn,
        columns=[
            "id",
            "account_id",
            "ts",
            "amount",
            "direction",
            "channel",
            "counterparty_name",
            "counterparty_account",
            "memo",
        ],
    )
    transactions["amount"] = transactions["amount"].astype(float)
    return {
        "customers": pd.DataFrame(cust, columns=["id", "full_name"]),
        "accounts": pd.DataFrame(acct, columns=["id", "customer_id"]),
        "transactions": transactions,
    }


async def persist_alerts(
    session: AsyncSession,
    results: list[AccountRisk],
    *,
    actor: str = "system:pipeline",
    model_info: dict | None = None,
) -> list[Alert]:
    """Replace the alert queue with the new detection run. Caller commits."""
    await session.execute(
        text("TRUNCATE decisions, case_evidence, cases, rule_hits, alerts RESTART IDENTITY CASCADE")
    )
    session.expunge_all()  # objects loaded before the TRUNCATE are stale
    alerts: list[Alert] = []
    for r in results:
        if not r.alert:
            continue
        alert = Alert(
            account_id=r.account_id,
            risk_score=r.risk_score,
            priority=r.priority,
            rule_score=r.rule_score,
            anomaly_score=r.anomaly_score,
            status="NEW",
            features=r.features,
        )
        alert.rule_hits = [
            RuleHit(
                rule_id=h.rule_id,
                severity=h.severity,
                description=h.description,
                txn_ids=h.txn_ids,
                details=h.details,
            )
            for h in r.hits
        ]
        session.add(alert)
        alerts.append(alert)
    await session.flush()
    for a in alerts:
        audit.record(
            session,
            actor=actor,
            action="ALERT_CREATED",
            entity_type="alert",
            entity_id=a.id,
            details={
                "account_id": a.account_id,
                "risk_score": a.risk_score,
                "priority": a.priority,
                "rules": [h.rule_id for h in a.rule_hits],
                "anomaly_score": a.anomaly_score,
                **({"model": model_info} if model_info else {}),
            },
        )
    return alerts
