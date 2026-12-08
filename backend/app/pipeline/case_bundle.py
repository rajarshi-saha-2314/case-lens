"""Export / import pre-generated AI case files.

Generating 20 case files costs ~340k LLM tokens, more than a free Groq tier allows per day. The dataset is
deterministic (seed 42), so case files generated once can be loaded into another database (e.g. Neon) without
calling the LLM again. Imported cases keep their original run metadata, and the import itself is audited.

    uv run python -m app.pipeline.case_bundle export [path]
    uv run python -m app.pipeline.run --skip-seed --cases-from data/demo_cases/cases.json --top-n 0
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import audit
from app.core.config import DATA_DIR
from app.db.models import Alert, AuditLog, Case, CaseEvidence, Transaction
from app.db.session import get_sessionmaker

DEFAULT_BUNDLE = DATA_DIR / "demo_cases" / "cases.json"
FORMAT = 1


class BundleMismatch(RuntimeError):
    pass


async def _fingerprint(session: AsyncSession) -> dict:
    n, max_id = (await session.execute(select(func.count(Transaction.id), func.max(Transaction.id)))).one()
    return {"transactions": n, "max_transaction_id": max_id}


async def export_cases(session: AsyncSession, path: Path = DEFAULT_BUNDLE) -> int:
    rows = (
        await session.execute(
            select(Case, Alert)
            .join(Alert, Alert.id == Case.alert_id)
            .where(Case.case_file.is_not(None))
            .order_by(Alert.risk_score.desc())
        )
    ).all()
    out = []
    for case, alert in rows:
        evidence = (
            (
                await session.execute(
                    select(CaseEvidence).where(CaseEvidence.case_id == case.id).order_by(CaseEvidence.ref_id)
                )
            )
            .scalars()
            .all()
        )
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
        out.append(
            {
                "account_id": alert.account_id,
                "risk_score": alert.risk_score,
                "case_file": case.case_file,
                "pii_map": case.pii_map,
                "flags": case.flags,
                "ai_recommendation": case.ai_recommendation,
                "llm_provider": case.llm_provider,
                "llm_model": case.llm_model,
                "prompt_version": case.prompt_version,
                "run_info": run.details if run else {},
                "evidence": [
                    {"ref_id": e.ref_id, "evidence_type": e.evidence_type, "content": e.content}
                    for e in evidence
                ],
            }
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "format": FORMAT,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "dataset": await _fingerprint(session),
        "cases": out,
    }
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
    return len(out)


async def import_cases(
    session: AsyncSession, path: Path = DEFAULT_BUNDLE, *, actor: str = "system:pipeline"
) -> list[int]:
    """Attach bundled case files to the current alerts of the same accounts. Caller commits."""
    bundle = json.loads(path.read_text(encoding="utf-8"))
    if bundle.get("format") != FORMAT:
        raise BundleMismatch(f"unsupported bundle format {bundle.get('format')}")
    if bundle["dataset"] != await _fingerprint(session):
        raise BundleMismatch("bundle was generated on a different dataset; reseed with the same seed first")
    alerts = {a.account_id: a for a in (await session.execute(select(Alert))).scalars()}
    has_case = set((await session.execute(select(Case.alert_id))).scalars())
    created = []
    for entry in bundle["cases"]:
        alert = alerts.get(entry["account_id"])
        if alert is None or alert.id in has_case:
            continue
        case = Case(
            alert_id=alert.id,
            status="OPEN",
            case_file=entry["case_file"],
            pii_map=entry["pii_map"],
            flags=entry["flags"],
            ai_recommendation=entry["ai_recommendation"],
            llm_provider=entry["llm_provider"],
            llm_model=entry["llm_model"],
            prompt_version=entry["prompt_version"],
        )
        session.add(case)
        await session.flush()
        session.add_all(CaseEvidence(case_id=case.id, **e) for e in entry["evidence"])
        alert.status = "IN_CASE"
        audit.record(
            session,
            actor=actor,
            action="AGENT_RUN",
            entity_type="case",
            entity_id=case.id,
            details={
                **entry["run_info"],
                "alert_id": alert.id,
                "imported_from": path.name,
                "note": "pre-generated case file imported; run metadata is from the original run",
            },
        )
        created.append(case.id)
    return created


async def _main(path: Path) -> None:
    async with get_sessionmaker()() as session:
        n = await export_cases(session, path)
    print(f"Exported {n} case files -> {path}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["export"])
    p.add_argument("path", nargs="?", default=str(DEFAULT_BUNDLE))
    a = p.parse_args()
    asyncio.run(_main(Path(a.path)))
